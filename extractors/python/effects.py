from __future__ import annotations

from extractors.python.models import BindingInfo, CallRecord, EffectEvent, ScopeSummary, SymbolRecord


def build_scope_summary(
    symbol: SymbolRecord,
    locals_: set[str],
    parameters: list[dict],
    calls: list[CallRecord],
    bindings: list[BindingInfo],
    events: list[EffectEvent],
    unresolved: list[dict],
    reads: set[str],
    writes: set[str],
    returns: set[str],
    yields: set[str],
) -> dict:
    summary = ScopeSummary(
        locals=sorted(locals_),
        parameters=parameters,
        effects={
            "reads": sorted(reads),
            "writes": sorted(writes),
            "returns": sorted(returns),
            "yields": sorted(yields),
        },
        calls=[
            {
                "target_symbol_id": call.dst_symbol_id,
                "display_name": call.display_name,
                "dispatch_kind": call.dispatch_kind,
                "confidence": call.confidence,
                "site_span": call.site_span,
            }
            for call in calls
        ],
        bindings=[
            {
                "binding_kind": binding.binding_kind,
                "native_library": binding.native_library,
                "native_symbol": binding.native_symbol,
                "confidence": binding.confidence,
            }
            for binding in bindings
        ],
        events=[
            {
                "kind": event.kind,
                "target": event.target,
                "span": event.span,
                "confidence": event.confidence,
            }
            for event in sorted(events, key=lambda item: (item.span[0], item.kind, item.target))
        ],
        unresolved=unresolved,
    )
    return {
        "symbol_id": symbol.symbol_id,
        "version_hash": symbol.version_hash,
        "summary_json": {
            "symbol_id": symbol.symbol_id,
            "signature": symbol.signature,
            "is_async": symbol.is_async,
            "decorators": symbol.decorators,
            "locals": summary.locals,
            "parameters": summary.parameters,
            "effects": summary.effects,
            "calls": summary.calls,
            "bindings": summary.bindings,
            "events": summary.events,
            "unresolved": summary.unresolved,
        },
    }
