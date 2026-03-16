from __future__ import annotations

from extractors.cpp.fallback import CppFallbackExtractor


CPP_SOURCE = b'''#include "math.hpp"
namespace demo {
class Calculator {
public:
    int add(int a, int b);
};
int multiply(int a, int b) {
    return a * b;
}
} // namespace demo
'''


def test_cpp_fallback_extractor_emits_symbols_graph_and_chunks():
    extractor = CppFallbackExtractor(repo_id='repo_cpp')

    result = extractor.extract('src/math.cpp', CPP_SOURCE)

    assert result.language == 'cpp'
    assert result.parse_status == 'ok'
    qualified_names = {node.get('qualified_name') for node in result.graph_nodes if 'Symbol' in node.get('labels', [])}
    assert 'src.math' in qualified_names
    assert 'src.math.demo' in qualified_names
    assert 'src.math.demo.Calculator' in qualified_names
    assert 'src.math.demo.Calculator.add' in qualified_names
    assert 'src.math.demo.multiply' in qualified_names
    assert any(edge['type'] == 'CONTAINS' for edge in result.graph_edges)
    alias_nodes = [node for node in result.graph_nodes if (node.get('metadata') or {}).get('alias_qualified_names')]
    assert alias_nodes or not any(edge['type'] == 'ALIAS_OF' for edge in result.graph_edges)
    assert any(chunk.qualified_name == 'src.math.demo.multiply' for chunk in result.chunks)
    assert any(dep['edge_kind'] == 'include' for dep in result.module_dependencies)
