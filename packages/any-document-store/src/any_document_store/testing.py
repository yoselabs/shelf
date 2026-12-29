from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_document_store import Delete, Document, Plain, Put, StaleError, Store

if TYPE_CHECKING:
    from collections.abc import Callable


class StoreContract:
    def test_records_are_selected_by_suffixless_id(self, store_factory: Callable[[], Store]) -> None:
        store = store_factory()
        saved = store.save([Put("base", Document({"x": 1})), Put("entries/p", Document([2]))], seen={"base": None, "entries/p": None})
        if saved != {name: value.digest for name, value in store.get().items()}:
            pytest.fail("store contract: saved == {name: value.digest for name, value in store.get().items()}")
        if store.get({"missing", "entries/p"}) != {"entries/p": store.get()["entries/p"]}:
            pytest.fail('store contract: store.get({"missing", "entries/p"}) == {"entries/p": store.get()["entries/p"]}')
        if store.get()["entries/p"].content != Document([2]):
            pytest.fail('store contract: store.get()["entries/p"].content == Document([2])')

    @pytest.mark.parametrize("relied", [False, True])
    def test_stale_names_moved_records_and_changes_nothing(self, store_factory: Callable[[], Store], *, relied: bool) -> None:
        store = store_factory()
        first = store.save([Put("a", Document(1))], seen={"a": None})
        store.save([Put("a", Document(2))], seen=first)
        before = store.get()
        changes = [Put("b", Document(3))] if relied else [Put("a", Document(3))]
        with pytest.raises(StaleError) as caught:
            store.save(changes, seen={**first, "b": None})
        if caught.value.ids != {"a"}:
            pytest.fail('store contract: caught.value.ids == {"a"}')
        if store.get() != before:
            pytest.fail("store contract: store.get() == before")

    def test_missing_seen_and_duplicate_ids_refuse_before_accept(self, store_factory: Callable[[], Store]) -> None:
        store = store_factory()
        with pytest.raises(ValueError, match="seen"):
            store.save([Put("a", Document(1))], seen={})
        with pytest.raises(ValueError, match="duplicate"):
            store.save([Put("a", Document(1)), Delete("a")], seen={"a": None})
        if store.get():
            pytest.fail("store contract: not store.get()")

    def test_repeat_bypasses_stale_and_accepts_and_absent_delete_is_noop(self, store_factory: Callable[[], Store]) -> None:
        store = store_factory()
        change = [Put("a", Document(1)), Delete("absent")]
        seen = {"a": None, "absent": None}
        saved = store.save(change, seen=seen)

        accepted: list[bool] = []

        if store.save(change, seen={**seen, "relied": "old"}, accept=lambda: accepted.append(True)) != saved:
            pytest.fail('store contract: store.save(change, seen={**seen, "relied": "old"}, accept=lambda: accepted.append(True)) == saved')
        if store.save([Delete("absent")], seen={"absent": "old"}, accept=lambda: accepted.append(True)):
            pytest.fail('store contract: not store.save([Delete("absent")], seen={"absent": "old"}, accept=lambda: accepted.append(True))')
        if accepted != [True, True]:
            pytest.fail("store contract: accepted == [True, True]")

    def test_accept_failure_on_repeat_propagates_without_changing_records(self, store_factory: Callable[[], Store]) -> None:
        store = store_factory()
        changes = [Put("a", Document(1))]
        saved = store.save(changes, seen={"a": None})
        calls: list[bool] = []

        def refuse() -> None:
            calls.append(True)
            message = "reject repeated candidate"
            raise RuntimeError(message)

        with pytest.raises(RuntimeError, match="reject repeated candidate"):
            store.save(changes, seen={"a": None}, accept=refuse)
        if calls != [True]:
            pytest.fail("store contract: calls == [True]")
        if store.get()["a"].digest != saved["a"]:
            pytest.fail('store contract: store.get()["a"].digest == saved["a"]')

    def test_accept_sees_candidate_and_failure_restores_all_records(self, store_factory: Callable[[], Store]) -> None:
        store = store_factory()
        seen = store.save([Put("a", Document(1)), Put("b", Document(2))], seen={"a": None, "b": None})
        before = store.get()
        calls: list[bool] = []

        def refuse() -> None:
            calls.append(True)
            if set(store.get()) != {"a", "new", "history/event"}:
                pytest.fail('store contract: set(store.get()) == {"a", "new", "history/event"}')
            if store.get()["a"].content != Document(3):
                pytest.fail('store contract: store.get()["a"].content == Document(3)')
            message = "reject candidate"
            raise RuntimeError(message)

        changes = [Put("a", Document(3)), Delete("b"), Put("new", Document(4)), Put("history/event", Document(5))]
        with pytest.raises(RuntimeError, match="reject candidate"):
            store.save(changes, seen={**seen, "new": None, "history/event": None}, accept=refuse)
        if calls != [True]:
            pytest.fail("store contract: calls == [True]")
        if store.get() != before:
            pytest.fail("store contract: store.get() == before")

    @pytest.mark.parametrize("delete", [False, True])
    def test_create_only_refuses_replacement_and_deletion_but_allows_repeat(
        self, store_factory: Callable[[], Store], *, delete: bool
    ) -> None:
        store = store_factory()
        initial = [Put("history/event", Document(1))]
        seen = store.save(initial, seen={"history/event": None})
        if store.save(initial, seen={"history/event": None}) != seen:
            pytest.fail('store contract: store.save(initial, seen={"history/event": None}) == seen')
        changes = [Put("ordinary", Document(99)), Delete("history/event") if delete else Put("history/event", Document(2))]
        with pytest.raises(ValueError, match="create-only"):
            store.save(changes, seen={**seen, "ordinary": None})
        if store.get()["history/event"].content != Document(1):
            pytest.fail('store contract: store.get()["history/event"].content == Document(1)')
        if "ordinary" in store.get():
            pytest.fail('store contract: "ordinary" not in store.get()')

    def test_put_documents_do_not_alias_memory(self, store_factory: Callable[[], Store]) -> None:
        store = store_factory()
        items: list[Plain] = [1]
        value: dict[str, Plain] = {"items": items}
        store.save([Put("a", Document(value))], seen={"a": None})
        items.append(2)
        read = store.get()["a"].content
        if read != Document({"items": [1]}):
            pytest.fail('store contract: read == Document({"items": [1]})')
        if not (isinstance(read, Document)):
            pytest.fail("store contract: isinstance(read, Document)")
        if not (isinstance(read.value, dict)):
            pytest.fail("store contract: isinstance(read.value, dict)")
        read.value.clear()
        if store.get()["a"].content != Document({"items": [1]}):
            pytest.fail('store contract: store.get()["a"].content == Document({"items": [1]})')
