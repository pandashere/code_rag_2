from __future__ import annotations

from pathlib import Path

from indexing.scope_planner import ScopePlanner
from mcp_task_adapter import MCPTaskAdapter, MCPTaskAdapterConfig


def build_sample_repo(root: Path) -> str:
    (root / 'app').mkdir(parents=True, exist_ok=True)
    (root / 'services').mkdir(parents=True, exist_ok=True)
    (root / 'storage').mkdir(parents=True, exist_ok=True)
    (root / 'tests').mkdir(parents=True, exist_ok=True)
    (root / 'app' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'services' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'storage' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'app' / 'main.py').write_text(
        'from services.user_service import UserService\n\n'
        'def main(user_id: str):\n'
        '    service = UserService()\n'
        '    return service.get_user(user_id)\n',
        encoding='utf-8',
    )
    (root / 'services' / 'user_service.py').write_text(
        'from storage.user_store import UserStore\n\n'
        'class UserService:\n'
        '    def __init__(self):\n'
        '        self.store = UserStore()\n\n'
        '    def get_user(self, user_id: str):\n'
        '        return self.store.get_user(user_id)\n',
        encoding='utf-8',
    )
    (root / 'storage' / 'user_store.py').write_text(
        'class UserStore:\n'
        '    def get_user(self, user_id: str):\n'
        '        return {"id": user_id}\n',
        encoding='utf-8',
    )
    (root / 'tests' / 'test_user_service.py').write_text(
        'def test_happy_path():\n'
        '    assert True\n',
        encoding='utf-8',
    )
    return root.as_posix()


def make_adapter(app, repo_root: str) -> MCPTaskAdapter:
    return MCPTaskAdapter(
        app.state.services,
        ScopePlanner(app.state.config),
        MCPTaskAdapterConfig(repo_root=repo_root, repo_name='sample-opencode-repo', profile='core_source'),
    )


def test_opencode_adapter_explain_repo_readiness_bootstraps_repo(app, tmp_path):
    repo_root = build_sample_repo(tmp_path / 'sample_repo')
    adapter = make_adapter(app, repo_root)

    result = adapter.explain_repo_readiness()

    assert result['coverage']['readiness_level'] == 'scoped_ready'
    assert result['coverage']['query_ready'] is True
    assert result['coverage']['coverage_scope']['requested_scope_complete'] is True
    assert result['coverage']['coverage_scope']['full_repo_scope'] is False
    assert result['next_actions']


def test_opencode_adapter_explain_scope_miss_flags_out_of_scope(app, tmp_path):
    repo_root = build_sample_repo(tmp_path / 'sample_repo_scope')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    result = adapter.explain_scope_miss(qualified_name='tests.test_user_service.test_happy_path')

    assert result['found_in_index'] is False
    assert result['likely_out_of_scope'] is True
    assert any(item.endswith('tests/test_user_service.py') for item in result['candidate_locations'])
    assert result['recommended_expansion']


def test_opencode_adapter_architecture_and_refactor_summary(app, tmp_path):
    repo_root = build_sample_repo(tmp_path / 'sample_repo_arch')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    overview = adapter.architecture_overview(max_items=5)
    path_result = adapter.find_entry_to_backend_path('services.user_service.UserService.get_user', max_paths=3)
    impact = adapter.refactor_impact_summary(qualified_name='services.user_service.UserService.get_user')

    assert overview['services']
    assert overview['stores']
    assert path_result['paths']
    roles = [node['role'] for node in path_result['paths'][0]['nodes']]
    assert 'service' in roles or 'entry' in roles
    assert impact['direct_callees']
    assert any('storage' in item for item in impact['related_files'])



def test_opencode_adapter_explain_state_derivation_and_landing_zone(app, tmp_path):
    repo_root = build_sample_repo(tmp_path / 'sample_repo_state')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    state = adapter.explain_state_derivation('repo_readiness')
    landing = adapter.suggest_feature_landing_zone('add a readiness explanation endpoint')

    assert state['state_value'] == 'scoped_ready'
    assert state['decision_path']
    assert state['source_refs']
    assert landing['candidate_files']
    assert landing['candidate_symbols']
    assert landing['services']


def test_opencode_adapter_refactor_summary_adds_risk_and_checks(app, tmp_path):
    repo_root = build_sample_repo(tmp_path / 'sample_repo_refactor')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    impact = adapter.refactor_impact_summary(qualified_name='services.user_service.UserService.get_user')

    assert impact['impact_level'] in {'low', 'medium', 'high'}
    assert impact['recommended_checks']
    assert 'analysis_not_full_repo' in impact['risk_notes']
    assert 'touches_store' in impact['role_flags']



def test_opencode_adapter_explain_code_change_scope(app, tmp_path):
    repo_root = build_sample_repo(tmp_path / 'sample_repo_change_scope')
    adapter = make_adapter(app, repo_root)
    adapter.ensure_repo()

    result = adapter.explain_code_change_scope('tests/test_user_service.py')

    assert result['likely_out_of_scope'] is True
    assert result['requires_full_repo_reindex'] is True
    assert result['coverage']['readiness_level'] == 'scoped_ready'
