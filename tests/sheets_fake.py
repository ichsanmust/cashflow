"""Google Sheets tiruan di memori, menjalankan permintaan yang sama dengan batchUpdate."""
import copy

from cashflow.sheets.layout import Book, Tab, expected_header, header_row


class FakeBook:
    def __init__(self):
        self.tabs = []      # {"id", "title", "rows", "cells"}, urut dari kiri
        self.protected = []

    def tab(self, title):
        return next(t for t in self.tabs if t["title"] == title)

    def titles(self):
        return [t["title"] for t in self.tabs]

    def values(self, title):
        """Tanpa sel dan baris kosong di ujung."""
        rows = [list(r) for r in self.tab(title)["cells"]]
        for r in rows:
            while r and r[-1] == "":
                r.pop()
        while rows and not rows[-1]:
            rows.pop()
        return rows

    def add(self, title, cells=()):
        """Tab yang dibuat pemilik sendiri."""
        self.tabs.append({"id": 9000 + len(self.tabs), "title": title, "rows": 1000, "cells": [list(r) for r in cells]})

    def _by_id(self, sheet_id):
        return next(t for t in self.tabs if t["id"] == sheet_id)

    def apply(self, requests):
        before = copy.deepcopy((self.tabs, self.protected))
        try:
            for request in requests:
                (kind, body), = request.items()
                getattr(self, f"_{kind}")(body)
        except Exception:
            self.tabs, self.protected = before   # semua atau tidak sama sekali
            raise

    def _addSheet(self, b):
        p = b["properties"]
        assert p["title"] not in self.titles() and p["sheetId"] not in [t["id"] for t in self.tabs]
        assert 0 <= p["index"] <= len(self.tabs)
        self.tabs.insert(p["index"], {"id": p["sheetId"], "title": p["title"], "rows": p["gridProperties"]["rowCount"], "cells": []})

    def _addProtectedRange(self, b):
        assert b["protectedRange"]["warningOnly"] is True
        self.protected.append(self._by_id(b["protectedRange"]["range"]["sheetId"])["title"])

    def _repeatCell(self, b):
        assert b["fields"] == "userEnteredFormat.numberFormat"

    def _updateDimensionProperties(self, b):
        self._by_id(b["range"]["sheetId"])

    def _updateSheetProperties(self, b):
        t = self._by_id(b["properties"]["sheetId"])
        if b["fields"] == "index":
            self.tabs.remove(t)
            self.tabs.insert(b["properties"]["index"], t)
        else:
            assert b["fields"] == "gridProperties.rowCount"
            t["rows"] = b["properties"]["gridProperties"]["rowCount"]

    @staticmethod
    def _value(cell):
        assert set(cell) <= {"userEnteredValue"}
        (kind, value), = cell.get("userEnteredValue", {"stringValue": ""}).items()
        assert kind in ("stringValue", "numberValue") and isinstance(value, str if kind == "stringValue" else (int, float))
        return value

    def _updateCells(self, b):
        r, t = b["range"], self._by_id(b["range"]["sheetId"])
        assert r["startRowIndex"] == r["startColumnIndex"] == 0 and b["fields"] == "userEnteredValue"
        width, rows = r["endColumnIndex"], [[self._value(c) for c in row["values"]] for row in b["rows"]]
        assert len(rows) <= t["rows"] and all(len(row) <= width for row in rows)
        assert len(rows) <= r.get("endRowIndex", t["rows"])
        for i in range(max(len(rows), min(len(t["cells"]), r.get("endRowIndex", len(t["cells"]))))):
            if i == len(t["cells"]):
                t["cells"].append([])
            new = rows[i] if i < len(rows) else []
            t["cells"][i] = new + [""] * (width - len(new)) + t["cells"][i][width:]

    def _appendCells(self, b):
        assert b["fields"] == "userEnteredValue"
        t = self._by_id(b["sheetId"])
        t["cells"] = self.values(t["title"]) + [[self._value(c) for c in row["values"]] for row in b["rows"]]

    def read(self) -> Book:
        tabs = []
        for i, t in enumerate(self.tabs):
            head, rows = expected_header(t["title"]), self.values(t["title"])
            found = ()
            if head and rows:
                at = header_row(t["title"]) - 1
                found = tuple(rows[at][:len(head)]) if at < len(rows) and rows[at] else ("?",)
            tabs.append(Tab(t["id"], t["title"], i, t["rows"], found))
        old = [tuple(r[:9]) for r in self.values("Semua transaksi")[1:] if r] if "Semua transaksi" in self.titles() else []
        return Book(tabs, old)
