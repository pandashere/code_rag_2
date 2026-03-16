from __future__ import annotations

import os

from config import AppConfig
from extractors.base import BaseExtractor
from extractors.cpp.clang_ast import ClangAstExtractor
from extractors.cpp.clangd_derived import apply_clangd_derived_graph
from extractors.cpp.compile_db import find_compile_commands, find_compile_commands_for_file
from extractors.cpp.merge import merge_cpp_extract_results
from extractors.cpp.tooling_binary import CppToolingBinary
from extractors.cpp.tooling_result import extract_result_from_observe_v1
from extractors.cpp.driver import ClangDriver
from extractors.cpp.fallback import CppFallbackExtractor
from extractors.models import ExtractResult




def _experimental_extractors_enabled(config: AppConfig) -> bool:
    if config.cpp.experimental_extractors_enabled:
        return True
    if os.getenv('CODE_RAG_CPP_ENABLE_EXPERIMENTAL_EXTRACTORS', '').lower() in {'1', 'true', 'yes', 'on'}:
        return True
    if os.getenv('CODE_RAG_CPP_USE_CLANG_AST', '').lower() in {'1', 'true', 'yes', 'on'}:
        return True
    if os.getenv('CODE_RAG_CPP_TOOLING_BIN'):
        return True
    return False

def _summarize_result(result: ExtractResult) -> dict[str, Any]:
    graph_nodes = result.graph_nodes or []
    alias_count = 0
    placeholder_count = 0
    candidate_edge_count = 0
    for node in graph_nodes:
        metadata = node.get('metadata') or {}
        if metadata.get('alias_qualified_names'):
            alias_count += 1
        if metadata.get('generated_placeholder'):
            placeholder_count += 1
    for edge in result.graph_edges or []:
        if edge.get('type') == 'MAY_CALL':
            candidate_edge_count += 1
    return {
        'alias_symbol_count': alias_count,
        'placeholder_symbol_count': placeholder_count,
        'candidate_edge_count': candidate_edge_count,
    }


class CppExtractor(BaseExtractor):
    def __init__(self, repo_id: str, repo_root: str, config: AppConfig | None = None) -> None:
        self.repo_id = repo_id
        self.repo_root = repo_root
        self.config = config or AppConfig()
        self.fallback = CppFallbackExtractor(repo_id)
        self.clang_ast = ClangAstExtractor(repo_id)
        self.driver = ClangDriver()
        self.tooling_binary = CppToolingBinary(repo_root, self.config.cpp)
        self._compile_db_path: str | None = None

    def extract(self, file_path: str, content: bytes, **kwargs) -> ExtractResult:
        relative = self._compile_db_path or find_compile_commands(self.repo_root, self.config.cpp)
        command = None
        self._compile_db_path = relative
        experimental_extractors = _experimental_extractors_enabled(self.config)
        use_tooling_binary = experimental_extractors and self.tooling_binary.probe().get('status') == 'tooling_binary_ready'
        use_clang_ast = experimental_extractors and os.getenv('CODE_RAG_CPP_USE_CLANG_AST', '').lower() in {'1', 'true', 'yes', 'on'}
        commands = find_compile_commands_for_file(self.repo_root, relative, file_path) if relative else []
        if commands:
            command = commands[0]
        if relative and (use_tooling_binary or use_clang_ast):
            if commands:
                bundles: list[dict[str, Any]] = []
                tooling_probe = {'status': 'tooling_binary_ready'} if use_tooling_binary else {'status': 'tooling_binary_missing'}
                for command in commands[:3]:
                    ast_result = None
                    if tooling_probe.get('status') == 'tooling_binary_ready':
                        tooling_result = self.tooling_binary.observe(command)
                        if tooling_result.get('status') == 'ok' and tooling_result.get('mode') == 'observe_v1':
                            result = extract_result_from_observe_v1(self.repo_id, file_path, content, tooling_result.get('result') or {})
                            result.raw.update({
                                'extractor_kind': 'cpp_tooling_binary_observe_v1',
                                'compile_db_path': relative,
                                'compile_command_hash': command.command_hash,
                                'tu_observation': {
                                    'file_path': file_path,
                                    'mode': 'observe_v1',
                                    **_summarize_result(result),
                                },
                            })
                            bundles.append({'command': command, 'ast_result': {'ast_kind': 'observe_v1'}, 'result': result})
                            continue
                        if tooling_result.get('status') == 'ok' and tooling_result.get('mode') == 'ast_dump_json':
                            ast_result = tooling_result
                    if ast_result is None and os.getenv('CODE_RAG_CPP_USE_CLANG_AST', '').lower() in {'1', 'true', 'yes', 'on'}:
                        ast_result = self.driver.ast_dump_json(command)
                    if ast_result.get("status") != "ok":
                        continue
                    result = self.clang_ast.extract(file_path, content, ast_result["payload"], repo_root=self.repo_root, compile_command=command)
                    result.raw.update({
                        'extractor_kind': 'cpp_clang_ast',
                        'compile_db_path': relative,
                        'compile_command_hash': command.command_hash,
                        'tu_observation': {
                            'ast_kind': ast_result.get('ast_kind'),
                            'inner_count': ast_result.get('inner_count'),
                            'file_path': file_path,
                            **_summarize_result(result),
                        },
                    })
                    bundles.append({'command': command, 'ast_result': ast_result, 'result': result})
                if bundles:
                    if len(bundles) == 1:
                        return apply_clangd_derived_graph(bundles[0]['result'], self.repo_root, self.config.cpp)
                    merged = merge_cpp_extract_results(bundles)
                    merged.raw.update({'compile_db_path': relative})
                    merged.raw['tu_observation'].update(_summarize_result(merged))
                    return apply_clangd_derived_graph(merged, self.repo_root, self.config.cpp)
        result = self.fallback.extract(file_path, content, repo_root=self.repo_root, compile_command=command if relative else None, **kwargs)
        result.raw.update({
            'extractor_kind': 'cpp_fallback',
            'legacy_extractor_mode': self.config.cpp.legacy_extractor_mode,
            'compile_db_path': relative,
            'compile_command_hash': command.command_hash if command is not None else None,
            'tu_observation': {
                'file_path': file_path,
                'mode': 'fallback',
                'compile_command_present': command is not None,
                **_summarize_result(result),
            },
        })
        return apply_clangd_derived_graph(result, self.repo_root, self.config.cpp)
