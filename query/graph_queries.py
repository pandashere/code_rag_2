from __future__ import annotations

FIND_CALLERS = "MATCH (caller)-[:CALLS*1..$depth]->(target {symbol_id: $symbol_id}) RETURN caller"
FIND_CALLEES = "MATCH (src {symbol_id: $symbol_id})-[:CALLS*1..$depth]->(callee) RETURN callee"
GET_CLASS_HIERARCHY = "MATCH (root:Class {symbol_id: $class_symbol_id}) RETURN root"
FIND_OVERRIDES = "MATCH (method {symbol_id: $method_symbol_id})-[:OVERRIDES*1..$depth]->(base) RETURN base"
