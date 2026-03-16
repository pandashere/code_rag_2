from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Any

from config import AppConfig
from indexing.change_detector import ChangeDetector


_COMMON_SOURCE_DIRS = [
    'src',
    'app',
    'api',
    'backend',
    'server',
    'service',
    'services',
    'lib',
    'libs',
    'core',
    'pkg',
    'packages',
    'indexing',
    'query',
    'storage',
    'embedding',
    'extractors',
]

_ROOT_CONFIG_FILES = [
    'pyproject.toml',
    'package.json',
    'package-lock.json',
    'tsconfig.json',
    'vite.config.ts',
    'vite.config.js',
    'requirements.txt',
    'requirements-dev.txt',
    'setup.py',
    'setup.cfg',
    'Dockerfile',
    'docker-compose.yml',
    'docker-compose.yaml',
    'Makefile',
    'config.py',
    'config.yaml',
    'config.yml',
]

_LANGUAGE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    'python': ('.py', '.pyi'),
    'typescript': ('.ts', '.tsx', '.cts', '.mts'),
    'javascript': ('.js', '.jsx', '.cjs', '.mjs'),
    'json': ('.json',),
    'yaml': ('.yaml', '.yml'),
    'toml': ('.toml',),
    'markdown': ('.md',),
    'shell': ('.sh', '.bash'),
}

_DEFAULT_EXCLUDE_RULES = [
    {'rule': 'vcs_dirs', 'patterns': ['.git/**', '**/.git/**']},
    {'rule': 'dependency_dirs', 'patterns': ['node_modules/**', '**/node_modules/**', 'vendor/**', '**/vendor/**', 'third_party/**', '**/third_party/**']},
    {'rule': 'build_outputs', 'patterns': ['dist/**', '**/dist/**', 'build/**', '**/build/**', 'target/**', '**/target/**']},
    {'rule': 'cache_dirs', 'patterns': ['__pycache__/**', '**/__pycache__/**', '.cache/**', '**/.cache/**', '.pytest_cache/**', '**/.pytest_cache/**', '.mypy_cache/**', '**/.mypy_cache/**', '.ruff_cache/**', '**/.ruff_cache/**', '.tox/**', '**/.tox/**']},
    {'rule': 'virtual_envs', 'patterns': ['.venv/**', '**/.venv/**', 'venv/**', '**/venv/**']},
    {'rule': 'tool_state_dirs', 'patterns': ['.code_rag_state/**', '**/.code_rag_state/**', '.demo_state/**', '**/.demo_state/**', '.self_bootstrap*/**', '**/.self_bootstrap*/**', '.verify_*/**', '**/.verify_*/**']},
    {'rule': 'binary_and_db_artifacts', 'patterns': ['*.db', '**/*.db', '*.sqlite', '**/*.sqlite', '*.sqlite3', '**/*.sqlite3', '*.pyc', '**/*.pyc']},
]

_PROFILE_EXCLUDE_RULES: dict[str, list[dict[str, Any]]] = {
    'core_source': [
        {'rule': 'profile_tests', 'patterns': ['tests/**', '**/tests/**']},
        {'rule': 'profile_docs', 'patterns': ['docs/**', '**/docs/**']},
        {'rule': 'profile_examples', 'patterns': ['examples/**', '**/examples/**']},
        {'rule': 'profile_fixtures', 'patterns': ['fixtures/**', '**/fixtures/**']},
        {'rule': 'profile_benchmarks', 'patterns': ['benchmarks/**', '**/benchmarks/**']},
    ]
}


class ScopePlanner:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.detector = ChangeDetector(config)

    def normalize_request(self, scope_request: dict[str, Any] | None = None) -> dict[str, Any]:
        raw = scope_request or {}
        profile = raw.get('profile')
        if profile == 'full_repo':
            profile = None
        return {
            'files': sorted({self._normalize_path(item) for item in raw.get('files', []) if item}),
            'dirs': sorted({self._normalize_path(item).strip('/') for item in raw.get('dirs', []) if item}),
            'include_globs': sorted({item for item in raw.get('include_globs', []) if item}),
            'exclude_globs': sorted({item for item in raw.get('exclude_globs', []) if item}),
            'languages': sorted({item.lower() for item in raw.get('languages', []) if item}),
            'profile': profile,
            'allow_dependency_expansion': bool(raw.get('allow_dependency_expansion', True)),
        }

    def default_exclude_patterns(self) -> list[str]:
        return [pattern for rule in _DEFAULT_EXCLUDE_RULES for pattern in rule['patterns']]

    def resolve(self, root_path: str, scope_request: dict[str, Any] | None = None) -> dict[str, Any]:
        request = self.normalize_request(scope_request)
        root = Path(root_path)
        all_files = sorted(item.relative_to(root).as_posix() for item in root.rglob('*') if item.is_file())
        rule_examples = self._match_rule_examples(all_files, _DEFAULT_EXCLUDE_RULES)
        default_patterns = self.default_exclude_patterns()
        default_visible = self.detector.discover_files(root_path, exclude_globs=default_patterns)

        profile_rules = _PROFILE_EXCLUDE_RULES.get(request['profile'] or '', [])
        profile_examples = self._match_rule_examples(default_visible, profile_rules)
        request_exclude_examples = self._match_custom_excludes(default_visible, request['exclude_globs'])
        effective_exclude_globs = [*default_patterns, *request['exclude_globs'], *[pattern for rule in profile_rules for pattern in rule['patterns']]]

        visible_files = self.detector.discover_files(root_path, exclude_globs=effective_exclude_globs)
        selected_files, effective_include_globs = self._select_files(root, visible_files, request)
        if request['languages']:
            selected_files = [path for path in selected_files if self._matches_languages(path, request['languages'])]
            effective_include_globs = [*effective_include_globs, *[f'language:{item}' for item in request['languages']]]
        explicit_scope = self._has_explicit_scope(request)
        if not explicit_scope:
            selected_files = list(visible_files)
            effective_include_globs = ['**/*']
        language_breakdown = self._language_breakdown(selected_files)
        excluded_summary = [
            *self._rule_summary(rule_examples),
            *self._rule_summary(profile_examples),
            *self._request_exclude_summary(request_exclude_examples),
        ]
        if explicit_scope:
            scope_filtered = [path for path in visible_files if path not in set(selected_files)]
            if scope_filtered:
                excluded_summary.append({'rule': 'scope_filters', 'count': len(scope_filtered), 'examples': scope_filtered[:5]})
        return {
            'scope_request': request,
            'explicit_scope': explicit_scope,
            'requested_files': sorted(selected_files) if explicit_scope else None,
            'included_file_count': len(selected_files),
            'candidate_file_count': len(visible_files),
            'language_breakdown': language_breakdown,
            'excluded_summary': excluded_summary,
            'expansion_plan': {'enabled': request['allow_dependency_expansion'], 'added_files': 0, 'reasons': []},
            'requested_scope_complete': False,
            'full_repo_scope': not explicit_scope,
            'coverage_kind': 'full_repo_complete' if not explicit_scope else 'scoped_complete',
            'scope_complete': not explicit_scope,
            'profile': request['profile'] or 'full_repo',
            'files_preview': sorted(selected_files)[:50],
            'effective_include_globs': effective_include_globs,
            'effective_exclude_globs': effective_exclude_globs,
        }

    def _select_files(self, root: Path, visible_files: list[str], request: dict[str, Any]) -> tuple[list[str], list[str]]:
        visible_set = set(visible_files)
        selected: set[str] = set()
        effective_include_globs: list[str] = []
        if request['profile'] == 'core_source':
            profile_files, profile_globs = self._match_core_source(root, visible_files)
            selected.update(profile_files)
            effective_include_globs.extend(profile_globs)
        for path in request['files']:
            if path in visible_set:
                selected.add(path)
                effective_include_globs.append(f'file:{path}')
        for directory in request['dirs']:
            prefix = directory.rstrip('/') + '/'
            matches = [path for path in visible_files if path == directory or path.startswith(prefix)]
            selected.update(matches)
            effective_include_globs.append(f'{directory}/**')
        for pattern in request['include_globs']:
            matches = [path for path in visible_files if fnmatch.fnmatch(path, pattern)]
            selected.update(matches)
            effective_include_globs.append(pattern)
        return sorted(selected), sorted(set(effective_include_globs))

    def _match_core_source(self, root: Path, visible_files: list[str]) -> tuple[list[str], list[str]]:
        top_level = {path.name for path in root.iterdir() if path.exists()} if root.exists() else set()
        selected: set[str] = set()
        matched_dirs = [item for item in _COMMON_SOURCE_DIRS if item in top_level]
        include_globs = [f'{item}/**' for item in matched_dirs]
        for path in visible_files:
            rel = Path(path)
            if rel.parts and rel.parts[0] in matched_dirs:
                selected.add(path)
            elif len(rel.parts) == 1 and (path in _ROOT_CONFIG_FILES or rel.suffix in {'.py', '.toml', '.yaml', '.yml', '.json'}):
                selected.add(path)
                include_globs.append(f'file:{path}')
        if selected:
            return sorted(selected), sorted(set(include_globs))
        fallback = [path for path in visible_files if Path(path).suffix in {'.py', '.pyi'}]
        return fallback, ['language:python']

    def _match_rule_examples(self, files: list[str], rules: list[dict[str, Any]]) -> dict[str, list[str]]:
        matches: dict[str, list[str]] = {}
        for path in files:
            for rule in rules:
                if any(fnmatch.fnmatch(path, pattern) for pattern in rule['patterns']):
                    matches.setdefault(rule['rule'], []).append(path)
                    break
        return matches

    def _match_custom_excludes(self, files: list[str], patterns: list[str]) -> list[str]:
        if not patterns:
            return []
        return [path for path in files if any(fnmatch.fnmatch(path, pattern) for pattern in patterns)]

    def _rule_summary(self, matches: dict[str, list[str]]) -> list[dict[str, Any]]:
        return [
            {'rule': rule, 'count': len(items), 'examples': items[:5]}
            for rule, items in sorted(matches.items())
            if items
        ]

    def _request_exclude_summary(self, matches: list[str]) -> list[dict[str, Any]]:
        if not matches:
            return []
        return [{'rule': 'request_excludes', 'count': len(matches), 'examples': matches[:5]}]

    def _language_breakdown(self, files: list[str]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for path in files:
            language = self._infer_language(path)
            counts[language] = counts.get(language, 0) + 1
        return dict(sorted(counts.items()))

    def _infer_language(self, path: str) -> str:
        suffix = Path(path).suffix.lower()
        for language, extensions in _LANGUAGE_EXTENSIONS.items():
            if suffix in extensions:
                return language
        return suffix.lstrip('.') or 'unknown'

    def _matches_languages(self, path: str, languages: list[str]) -> bool:
        suffix = Path(path).suffix.lower()
        normalized = {item.lower() for item in languages}
        for language in normalized:
            if suffix in _LANGUAGE_EXTENSIONS.get(language, ()):  # pragma: no branch
                return True
        return False

    def _has_explicit_scope(self, request: dict[str, Any]) -> bool:
        return bool(request['files'] or request['dirs'] or request['include_globs'] or request['languages'] or request['profile'])

    def _normalize_path(self, value: str) -> str:
        return Path(value).as_posix().lstrip('./')
