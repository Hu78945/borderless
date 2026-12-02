"""Static query cost limit (depth and alias limits come from Strawberry's built-in extensions).

Cost = number of fields that may be resolved. A field taking `first` multiplies the cost of its children by
that page size. Validation runs before variables are known, so `first: $var` is costed at the page cap."""

from graphql import (
    FieldNode,
    FragmentSpreadNode,
    GraphQLError,
    InlineFragmentNode,
    IntValueNode,
    SelectionSetNode,
    ValidationRule,
)


def query_cost_rule(max_cost: int, page_cap: int) -> type[ValidationRule]:
    class QueryCost(ValidationRule):
        def enter_operation_definition(self, node, *_):
            cost = self._cost(node.selection_set, 1, frozenset())
            if cost > max_cost:
                self.report_error(GraphQLError(f"Query cost {cost} exceeds the limit of {max_cost}.", node))

        def _page(self, field: FieldNode) -> int:
            for arg in field.arguments or ():
                if arg.name.value == "first":
                    return int(arg.value.value) if isinstance(arg.value, IntValueNode) else page_cap
            return 1  # ponytail: un-paginated child lists count once; give them `first` if they grow large

        def _cost(self, sel: SelectionSetNode, mult: int, seen: frozenset[str]) -> int:
            total = 0
            for s in sel.selections:
                if isinstance(s, FieldNode):
                    total += mult
                    if s.selection_set:
                        total += self._cost(s.selection_set, mult * self._page(s), seen)
                elif isinstance(s, InlineFragmentNode):
                    total += self._cost(s.selection_set, mult, seen)
                elif isinstance(s, FragmentSpreadNode) and s.name.value not in seen:
                    frag = self.context.get_fragment(s.name.value)
                    if frag:
                        total += self._cost(frag.selection_set, mult, seen | {s.name.value})
            return total

    return QueryCost
