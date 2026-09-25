"""
The subject dossier: the printable per-person page.

Everything on the page is data the derivation pipeline already computed and
had nowhere to show in one place: the call detail records, the transactions,
the tower co-locations, the assertion ledger behind every link, and the
anomaly detectors' findings about this particular subject.

Three rules shape it.

A document, not a panel. It carries a Print button and is rendered straight to
a printer or PDF, so it stays paper-white with dark text in both themes (see
`apply_paper_palette`), uses document typography rather than app chrome, and
puts nothing on the page that would not belong in a printed annexure. Tables
are rendered as rich text in a single QLabel rather than as QTableWidgets: a
table widget brings scrollbars, selection highlights and a viewport that has
to be sized by hand, none of which mean anything on paper.

Absence of evidence is reported, not omitted. A section with no data says "No
call records on file for this subject" rather than disappearing. A missing
section on a printed dossier is ambiguous between nothing found and nobody
looking.

Every claim is attributable. The evidence section names the source file or
FIR, the method by which the claim was obtained, and the confidence that
follows from it, so the page shows what the record supports and how strongly
rather than asserting bare facts.
"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QFrame,
    QScrollArea, QPushButton, QSizePolicy
)

from core import subject as subject_facts
from style import P, apply_paper_palette, PAPER_INK, PAPER_MUTED, TAB_PHOTO_W, TAB_PHOTO_H

# Paper-safe inks. The app palette's tier colours are tuned for a dark canvas
# and wash out on white, so the document keeps its own set: same meanings in
# print-legible weights.
PAPER_RULE = "#d6d9e3"
PAPER_ZEBRA = "#f7f8fa"
PAPER_HEAD = "#eef0f4"
PAPER_TIER = {
    "corroborated": "#1f6f52",
    "single_source": "#8a6414",
    "hypothesis": "#5f4f96",
}
PAPER_RISK = {
    "High": "#a32020",
    "Medium": "#8a6414",
    "Low": "#1f6f52",
    "Unclassified": PAPER_MUTED,
}

MAX_LOG_ROWS = 14          # a dossier lists the recent record and counts the rest

# The ledger's own method labels are written for a wide table ("Structured
# record (CSV row)"); in a seven-column document table they wrap to three lines
# each. Same meanings, column-width words.
METHOD_SHORT = {
    "analyst": "Analyst assertion",
    "csv_row": "CSV row",
    "structured_field": "Case-file field",
    "ai_extraction": "AI (document)",
    "ai_text_extraction": "AI (free text)",
    "tower_colocation": "Tower co-location",
    "inference": "Inference",
}


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _fmt_duration(seconds):
    total = subject_facts.seconds_or_none(seconds)
    if total is None:
        return "—"
    if total < 60:
        return f"{total}s"
    return f"{total // 60}m {total % 60:02d}s"


def _fmt_amount(amount):
    try:
        return f"₹{float(amount):,.0f}"
    except (TypeError, ValueError):
        return "—"


class ProfileViewMixin:
    """Builds the printable dossier. Mixed into MainWindow, so it reads
    self.graph / self.engine / self.ingested_records directly, the same way
    GraphViewMixin does."""

    # =======================================================================
    # Data gathering: everything the page needs, in one pass
    # =======================================================================

    def _person_dossier(self, name):
        """Every record that mentions this subject; see `core.subject`.

        The gathering is not a UI concern and does not live here. The printed
        dossier and every other caller have to agree about what is on file for
        a person, down to which spelling of the name the call records were
        filed under, so raw event names are routed through
        engine.canonical_name().
        """
        return subject_facts.person_dossier(
            name,
            engine=getattr(self, "engine", None),
            ingested_records=getattr(self, "ingested_records", []) or [],
            anomalies=getattr(self, "_anomalies", None),
        )

    def _associate_rows(self, name):
        """One row per direct link, carrying the edge's own evidence summary."""
        return subject_facts.associate_rows(getattr(self, "graph", None), name)

    def _dossier_evidence_rows(self, dossier):
        """Assertions collapsed to one row per (counterparty, source, method)."""
        return subject_facts.evidence_rows(
            dossier, engine=getattr(self, "engine", None))

    @staticmethod
    def _confidence_colour(value):
        """Band the number by its own value, not by the pair's tier.

        Colouring a row's confidence by the link's tier put two 0.95 rows on
        screen in different colours, because one counterparty happened to be
        corroborated elsewhere. In this table the colour means what the cell
        beside it says.
        """
        if value >= 0.90:
            return PAPER_TIER["corroborated"]
        if value >= 0.50:
            return PAPER_TIER["single_source"]
        return PAPER_TIER["hypothesis"]

    # =======================================================================
    # Paper furniture
    # =======================================================================

    def _paper_heading(self, layout, text, note=None):
        """A dossier section head: small letterspaced caps over a hairline.

        Not a QGroupBox with a coloured title. A page of identical bordered
        boxes gives every section the same visual weight.
        """
        holder = QVBoxLayout()
        holder.setSpacing(3)
        row = QHBoxLayout()
        row.setSpacing(8)
        title = QLabel(text.upper())
        title.setStyleSheet(
            f"color: {PAPER_INK}; font-size: 9pt; font-weight: 700; letter-spacing: 1.2px;")
        row.addWidget(title)
        if note:
            hint = QLabel(note)
            hint.setStyleSheet(f"color: {PAPER_MUTED}; font-size: 8.5pt;")
            row.addWidget(hint)
        row.addStretch()
        holder.addLayout(row)
        rule = QFrame()
        rule.setFrameShape(QFrame.HLine)
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background-color: {PAPER_INK}; border: none;")
        holder.addWidget(rule)
        layout.addLayout(holder)

    def _paper_fields(self, layout, rows):
        grid = QGridLayout()
        grid.setColumnMinimumWidth(0, 150)
        grid.setColumnStretch(1, 1)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        for index, (label, value) in enumerate(rows):
            key = QLabel(str(label))
            key.setStyleSheet(f"color: {PAPER_MUTED}; font-size: 9.5pt; font-weight: 600;")
            val = QLabel(str(value))
            val.setWordWrap(True)
            val.setStyleSheet(f"color: {PAPER_INK}; font-size: 9.5pt;")
            grid.addWidget(key, index, 0, Qt.AlignTop)
            grid.addWidget(val, index, 1, Qt.AlignTop)
        layout.addLayout(grid)

    def _paper_table(self, layout, headers, rows, aligns=None, widths=None):
        """A table as rich text in one label.

        A QTableWidget on a printable page brings a viewport, scrollbars and a
        selection model that have no meaning on paper, and has to be measured
        and resized by hand to avoid clipping its own last row. Rich text lays
        itself out, wraps, and renders through QWidget.render() unchanged.

        Pass `widths` on any table with more than four columns. Left to
        itself the layout sizes each column to its content, which pushes a
        right-aligned number hard against the cell beside it and lets one
        long value squeeze everything else into wrapping.
        """
        aligns = aligns or ["left"] * len(headers)
        html = [
            '<table width="100%" cellspacing="0" cellpadding="5" '
            'style="font-size:9pt;">',
            f'<tr bgcolor="{PAPER_HEAD}">',
        ]
        for index, (header, align) in enumerate(zip(headers, aligns)):
            width = f' width="{widths[index]}%"' if widths else ""
            html.append(
                f'<td align="{align}"{width}><span style="color:{PAPER_MUTED};'
                f'font-weight:700;font-size:8pt;">{_esc(header).upper()}</span></td>'
            )
        html.append("</tr>")
        for index, row in enumerate(rows):
            background = f' bgcolor="{PAPER_ZEBRA}"' if index % 2 else ""
            html.append(f"<tr{background}>")
            for cell, align in zip(row, aligns):
                html.append(f'<td align="{align}">{cell}</td>')
            html.append("</tr>")
        html.append("</table>")

        label = QLabel("".join(html))
        label.setTextFormat(Qt.RichText)
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        label.setStyleSheet(f"color: {PAPER_INK};")
        layout.addWidget(label)

    def _paper_note(self, layout, text):
        """States what the file does not contain, never leaving it implicit."""
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(
            f"color: {PAPER_MUTED}; font-size: 9.5pt; font-style: italic; padding: 2px 0px;")
        layout.addWidget(label)

    def _stat_cell(self, value, caption, colour=None):
        cell = QWidget()
        box = QVBoxLayout(cell)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(1)
        big = QLabel(str(value))
        big.setStyleSheet(
            f"color: {colour or PAPER_INK}; font-size: 14pt; font-weight: 700;")
        small = QLabel(caption.upper())
        small.setStyleSheet(
            f"color: {PAPER_MUTED}; font-size: 7.5pt; font-weight: 600; letter-spacing: 0.8px;")
        box.addWidget(big)
        box.addWidget(small)
        return cell

    # =======================================================================
    # The page
    # =======================================================================

    def _build_person_detail_widget(self, name):
        """The full printable dossier for one entity."""
        details = self._get_person_details(name)
        dossier = self._person_dossier(name)
        associates = self._associate_rows(name)
        evidence = self._dossier_evidence_rows(dossier)

        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        # Toolbar row, kept outside the printable page so it never prints.
        bar = QWidget()
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 10, 16, 10)
        bar_layout.addStretch()
        photo_btn = QPushButton("📷 Set Photo")
        photo_btn.setCursor(Qt.PointingHandCursor)
        photo_btn.setStyleSheet(f"""
            QPushButton {{
                padding: 6px 14px; background-color: #ffffff; color: {PAPER_INK};
                border: 1px solid {PAPER_RULE}; border-radius: 6px; font-weight: 600;
            }}
            QPushButton:hover {{ background-color: #f4f5f8; }}
        """)
        photo_btn.clicked.connect(lambda checked=False, n=name: self.set_person_photo(n))
        bar_layout.addWidget(photo_btn)
        print_btn = QPushButton("🖶  Print Profile")
        print_btn.setCursor(Qt.PointingHandCursor)
        print_btn.setStyleSheet(f"""
            QPushButton {{
                padding: 6px 14px; background-color: {P.ACCENT}; color: white;
                border: none; border-radius: 6px; font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {P.ACCENT_HOVER}; }}
        """)
        bar_layout.addWidget(print_btn)
        bar.setStyleSheet(f"background-color: #eef0f4; border-bottom: 1px solid {PAPER_RULE};")
        outer_layout.addWidget(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        # QFrame, not QWidget: a plain QWidget does not paint a stylesheet
        # background, so #ProfilePage's white was ignored while its dark-on-
        # paper text colour still applied, and the page rendered as near-black
        # text on the near-black app.
        page = QFrame()
        page.setObjectName("ProfilePage")
        apply_paper_palette(page)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(40, 32, 40, 36)
        page_layout.setSpacing(20)

        self._build_dossier_masthead(page_layout, name, details, dossier, evidence)
        self._build_dossier_identity(page_layout, details, dossier)
        self._build_dossier_case(page_layout, details)
        self._build_dossier_flags(page_layout, dossier)
        self._build_dossier_network(page_layout, details, dossier, associates)
        self._build_dossier_communications(page_layout, dossier)
        self._build_dossier_financial(page_layout, dossier)
        self._build_dossier_movement(page_layout, dossier)
        self._build_dossier_evidence(page_layout, dossier, evidence)

        if details["notes"]:
            self._paper_heading(page_layout, "Additional notes")
            self._paper_fields(page_layout, [("Notes", details["notes"])])

        # No trailing stretch: this is a document, and a stretch here opened a
        # band of blank paper between the last section and the footer.
        footer = QLabel(
            "Generated by the Criminal Network Analysis workbench — synthetic/demo data only. "
            "Confidence values reflect how each claim was obtained, not a verdict; "
            "hypotheses are not evidence."
        )
        footer.setWordWrap(True)
        footer.setStyleSheet(f"color: {PAPER_MUTED}; font-size: 8pt; margin-top: 12px;")
        page_layout.addWidget(footer)

        scroll.setWidget(page)
        outer_layout.addWidget(scroll)
        print_btn.clicked.connect(lambda: self._print_widget(page))
        return outer

    # -- sections ------------------------------------------------------------

    def _build_dossier_masthead(self, layout, name, details, dossier, evidence):
        header = QHBoxLayout()
        header.setSpacing(22)

        photo = QLabel()
        photo.setFixedSize(TAB_PHOTO_W, TAB_PHOTO_H)
        photo.setAlignment(Qt.AlignCenter)
        photo.setWordWrap(True)
        photo.setObjectName("PaperPhotoFrame")
        self._apply_photo_to_label(photo, name, TAB_PHOTO_W, TAB_PHOTO_H)
        header.addWidget(photo, alignment=Qt.AlignTop)

        column = QVBoxLayout()
        column.setSpacing(3)

        kicker = QLabel("SUBJECT DOSSIER")
        kicker.setStyleSheet(
            f"color: {PAPER_MUTED}; font-size: 8pt; font-weight: 700; letter-spacing: 1.6px;")
        column.addWidget(kicker)

        title = QLabel(name)
        title.setStyleSheet(f"font-size: 21pt; font-weight: 700; color: {PAPER_INK};")
        column.addWidget(title)

        fir_text = ", ".join(details["firs"]) if details["firs"] else "Unlinked"
        subtitle = QLabel(f"{' / '.join(details['roles'])}  ·  FIR {fir_text}")
        subtitle.setStyleSheet(f"font-size: 11pt; color: {PAPER_MUTED};")
        column.addWidget(subtitle)

        rule = QFrame()
        rule.setFrameShape(QFrame.HLine)
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background-color: {PAPER_RULE}; border: none;")
        column.addSpacing(8)
        column.addWidget(rule)
        column.addSpacing(8)

        # The risk band used to be a full-width saturated red slab, which gave
        # one derived label more visual weight than everything measured on the
        # page. It sits here as a figure among figures, with colour carrying
        # the level.
        stats = QHBoxLayout()
        stats.setSpacing(26)
        role = dossier["role"].get("role") or "Unclassified"
        stats.addWidget(self._stat_cell(
            details["risk"], "risk level", PAPER_RISK.get(details["risk"], PAPER_MUTED)))
        stats.addWidget(self._stat_cell(details["degree"], "direct links"))
        stats.addWidget(self._stat_cell(len(dossier["assertions"]), "evidence items"))
        stats.addWidget(self._stat_cell(
            len({a.source_ref for a in dossier["assertions"]}), "sources"))
        stats.addWidget(self._stat_cell(role, "network role"))
        stats.addStretch()
        column.addLayout(stats)

        if details["is_bridge"]:
            flag = QLabel(
                "Structural bridge — removing this subject disconnects parts of the network.")
            flag.setStyleSheet(
                f"color: {PAPER_RISK['High']}; font-size: 9.5pt; font-weight: 600; margin-top: 8px;")
            column.addWidget(flag)

        # No stretch in this column: it absorbed the header row's surplus
        # height and opened ~130px of blank paper under the masthead on any
        # subject without a bridge warning to fill it.
        header.addLayout(column, 1)
        header.setAlignment(Qt.AlignTop)
        layout.addLayout(header)

    def _build_dossier_identity(self, layout, details, dossier):
        entity = dossier["entity"]
        phones, accounts, addresses = [], [], []
        if entity is not None:
            phones = sorted(entity.identifier_values("phone"))
            accounts = sorted(entity.identifier_values("account"))
            addresses = sorted(entity.identifier_values("address"))

        aliases = details["aliases"]
        if entity is not None:
            other_names = sorted(entity.aliases - {entity.canonical_name})
            if other_names:
                aliases = ", ".join(other_names)

        self._paper_heading(layout, "Identity")
        self._paper_fields(layout, [
            ("Also recorded as", aliases),
            ("Phone number(s)", ", ".join(phones) if phones else details["phone"]),
            ("Account(s)", ", ".join(accounts) if accounts else "Not on record"),
            ("Address", ", ".join(addresses) if addresses else details["address"]),
            ("Appears in", ", ".join(sorted(entity.source_refs)) if entity is not None
             and entity.source_refs else "—"),
        ])

    def _build_dossier_case(self, layout, details):
        self._paper_heading(layout, "Case involvement")
        self._paper_fields(layout, [
            ("Linked FIR(s)", ", ".join(details["firs"]) if details["firs"] else "Unlinked"),
            ("Sections of law", ", ".join(details["sections"])),
            ("Police station(s)", ", ".join(details["stations"])),
            ("District(s)", ", ".join(details["districts"])),
            ("Case notes", ", ".join(details["relation_notes"])
             if details["relation_notes"] else "None on record"),
        ])

    def _build_dossier_flags(self, layout, dossier):
        """Anomaly detector output about this subject specifically.

        The detectors run on every rebuild, but their output was only visible
        in the Suspicious Patterns tab, aggregated across the whole network.
        The per-subject findings are repeated here so the page about one
        person carries them.
        """
        spikes, outliers = dossier["spikes"], dossier["outliers"]
        role_flags = dossier["role"].get("flags") or []
        if not (spikes or outliers or role_flags):
            return

        self._paper_heading(layout, "Flags and anomalies",
                            "detected automatically — each states the metric behind it")
        rows = []
        for flag in role_flags:
            rows.append((
                '<span style="font-weight:600;">Network role</span>',
                _esc(flag), "roles analysis"))
        for spike in spikes:
            other = [p for p in spike.get("pair", ()) if p != dossier["subject"]]
            rows.append((
                '<span style="font-weight:600;">Call frequency spike</span>',
                f"{spike.get('count')} calls with {_esc(other[0] if other else '?')} on "
                f"{_esc(spike.get('date'))} against a baseline of "
                f"{spike.get('baseline_mean')} per day (z = {spike.get('z_score')})",
                _esc(spike.get("source_file", ""))))
        for outlier in outliers:
            outgoing = outlier.get("from") == dossier["subject"]
            direction = "paid to" if outgoing else "received from"
            other = outlier.get("to") if outgoing else outlier.get("from")
            rows.append((
                '<span style="font-weight:600;">Transaction outlier</span>',
                f"{_fmt_amount(outlier.get('amount'))} {direction} {_esc(other)} on "
                f"{_esc(outlier.get('date'))} — {_esc(outlier.get('reason'))} "
                f"(Tukey fence {_fmt_amount(outlier.get('bound'))})",
                _esc(outlier.get("source_file", ""))))
        self._paper_table(layout, ["Finding", "Detail", "Source"], rows,
                          ["left", "left", "left"], [20, 58, 22])

    def _build_dossier_network(self, layout, details, dossier, associates):
        role = dossier["role"]
        self._paper_heading(layout, "Network position")
        rows = [
            ("Classified role", f"{role.get('role', 'Unclassified')} — "
                                f"{role.get('role_description', 'no classification available')}"),
            ("Direct connections", str(details["degree"])),
            ("Betweenness centrality", f"{details['betweenness']:.3f}"),
            ("Eigenvector centrality", f"{details['eigenvector']:.3f}"),
            ("Community (Louvain)", str(details["community"])),
            ("Structural bridge", "Yes — connects otherwise separate clusters"
             if details["is_bridge"] else "No"),
        ]
        covert = role.get("covert_ratio")
        if covert is not None:
            rows.append((
                "Covert ratio",
                f"{covert:+.2f} — brokerage percentile minus degree percentile. "
                f"A high value marks someone who sits on many paths while keeping "
                f"few direct contacts."))
        self._paper_fields(layout, rows)

        if not associates:
            self._paper_note(layout, "No linked entities in the current graph projection.")
            return

        self._paper_heading(layout, "Known associates",
                            f"{len(associates)} direct link(s), strongest first")
        rows = []
        for item in associates:
            tier_colour = PAPER_TIER.get(item["tier"], PAPER_MUTED)
            tier_text = item["tier"].replace("_", " ")
            if item["verification"] == "confirmed":
                tier_text += " · analyst-verified"
            # Confidence and tier are one cell: the tier is what the number
            # means, and as separate right- and left-aligned columns they ended
            # up jammed against each other with no gutter.
            rows.append((
                f'<span style="font-weight:600;">{_esc(item["name"])}</span>',
                _esc(item["relation"]),
                f'<span style="color:{tier_colour};font-weight:700;">'
                f'{item["confidence"]:.2f}</span>'
                f'<span style="color:{tier_colour};">&nbsp; {_esc(tier_text)}</span>',
                f'{item["sources"]} source(s), {item["events"]} event(s)',
            ))
        self._paper_table(
            layout,
            ["Associate", "Relationship", "Evidence", "Basis"],
            rows, ["left", "left", "left", "left"], [24, 18, 32, 26])

    def _build_dossier_communications(self, layout, dossier):
        calls, contacts = dossier["calls"], dossier["contacts"]
        self._paper_heading(layout, "Communications",
                            "from call detail records" if calls else None)
        if not calls:
            self._paper_note(
                layout, "No call detail records on file for this subject.")
            return

        total_seconds = sum(
            subject_facts.seconds_or_none(c.get("duration_sec")) or 0 for c in calls)
        stamps = sorted(c["timestamp"] for c in calls if c["timestamp"])
        span = f"{stamps[0]} to {stamps[-1]}" if stamps else "not recorded"
        self._paper_fields(layout, [
            ("Calls on record", f"{len(calls)} across {len(contacts)} contact(s)"),
            ("Period covered", span),
            ("Total call time", _fmt_duration(total_seconds)),
            ("Source file(s)", ", ".join(sorted({c["source_file"] for c in calls}))),
        ])

        rows = []
        for contact, summary in sorted(
                contacts.items(), key=lambda kv: -kv[1]["calls"]):
            rows.append((
                f'<span style="font-weight:600;">{_esc(contact)}</span>',
                str(summary["calls"]),
                _fmt_duration(summary["seconds"]),
                _esc(summary["first"] or "—"),
                _esc(summary["last"] or "—"),
            ))
        self._paper_table(
            layout, ["Contact", "Calls", "Total time", "First", "Last"], rows,
            ["left", "right", "right", "left", "left"], [26, 9, 15, 25, 25])

        shown = calls[:MAX_LOG_ROWS]
        log_rows = []
        for call in shown:
            tower = call.get("tower_id")
            log_rows.append((
                _esc(call["timestamp"] or "—"),
                "outgoing" if call["outgoing"] else "incoming",
                f'<span style="font-weight:600;">{_esc(call["other"])}</span>',
                _fmt_duration(call.get("duration_sec")),
                _esc(tower) if tower else "—",
            ))
        note = (f"most recent {len(shown)} of {len(calls)}"
                if len(calls) > len(shown) else f"all {len(calls)}")
        self._paper_heading(layout, "Call log", note)
        self._paper_table(
            layout, ["Timestamp", "Direction", "Other party", "Duration", "Serving cell"],
            log_rows, ["left", "left", "left", "right", "left"], [24, 14, 26, 13, 23])

    def _build_dossier_financial(self, layout, dossier):
        transactions = dossier["transactions"]
        self._paper_heading(layout, "Financial activity",
                            "from transaction records" if transactions else None)
        if not transactions:
            self._paper_note(layout, "No financial records on file for this subject.")
            return

        sent = sum(v["sent"] for v in dossier["counterparties"].values())
        received = sum(v["received"] for v in dossier["counterparties"].values())
        self._paper_fields(layout, [
            ("Transactions on record",
             f"{len(transactions)} with {len(dossier['counterparties'])} counterparty(ies)"),
            ("Value out / in", f"{_fmt_amount(sent)} paid, {_fmt_amount(received)} received"),
            ("Source file(s)", ", ".join(sorted({t["source_file"] for t in transactions}))),
        ])

        rows = []
        for transaction in transactions[:MAX_LOG_ROWS]:
            rows.append((
                _esc(transaction["timestamp"] or "—"),
                "paid" if transaction["outgoing"] else "received",
                f'<span style="font-weight:600;">{_esc(transaction["other"])}</span>',
                _esc(transaction.get("transaction_type") or "—"),
                f'<span style="font-weight:600;">'
                f'{_fmt_amount(transaction.get("amount"))}</span>',
            ))
        self._paper_table(
            layout, ["Date", "Direction", "Counterparty", "Instrument", "Amount"],
            rows, ["left", "left", "left", "left", "right"], [18, 13, 28, 21, 20])
        if len(transactions) > MAX_LOG_ROWS:
            self._paper_note(
                layout, f"{len(transactions) - MAX_LOG_ROWS} earlier transaction(s) not listed.")

    def _build_dossier_movement(self, layout, dossier):
        meetings = dossier["colocations"]
        self._paper_heading(layout, "Movement and co-location",
                            "tower dumps — only the caller's own cell is located")
        if not meetings:
            self._paper_note(
                layout, "No tower co-locations on file for this subject.")
            return

        rows = []
        for meeting in meetings[:MAX_LOG_ROWS]:
            pair = tuple(sorted((dossier["subject"], meeting["other"])))
            notable = pair in dossier["notable_pairs"]
            rows.append((
                _esc(meeting.get("time_a") or "—"),
                f'<span style="font-weight:600;">{_esc(meeting["other"])}</span>',
                _esc(meeting.get("tower_id") or "—"),
                f'{meeting.get("gap_minutes", 0):.0f} min',
                ('<span style="font-weight:600;">undocumented contact</span>'
                 if notable else "corroborates a known link"),
            ))
        self._paper_table(
            layout, ["Time", "Also at this cell", "Tower", "Time apart", "Significance"],
            rows, ["left", "left", "left", "right", "left"], [21, 24, 14, 12, 29])
        self._paper_note(
            layout,
            "Co-location places two handsets at one cell within a short window. It is "
            "proximity, not a meeting, and it is evidence only where the two parties have "
            "no documented contact already.")

    def _build_dossier_evidence(self, layout, dossier, evidence):
        self._paper_heading(
            layout, "Evidence ledger",
            f"{len(dossier['assertions'])} assertion(s), grouped by source and method")
        if not evidence:
            self._paper_note(layout, "No assertions recorded against this subject.")
            return

        rows = []
        for item in evidence:
            tier_colour = self._confidence_colour(item["confidence"])
            window = ""
            if item["first"] and item["last"]:
                window = (item["first"] if item["first"] == item["last"]
                          else f"{item['first']} – {item['last']}")
            locator = ", ".join(item["locators"])
            if item["count"] > len(item["locators"]) and item["locators"]:
                locator += ", …"
            # Locator and period ride under the source as one grey sub-line.
            # As their own columns they made a seven-column table in which
            # every method label wrapped to three lines.
            detail = " · ".join(part for part in (locator, window) if part)
            rows.append((
                f'<span style="font-weight:600;">{_esc(item["other"])}</span>',
                _esc(item["predicate"]),
                f'{_esc(item["source_ref"])}'
                + (f'<br><span style="color:{PAPER_MUTED};font-size:8pt;">{_esc(detail)}</span>'
                   if detail else ""),
                _esc(METHOD_SHORT.get(item["method"], item["method_label"])),
                str(item["count"]),
                f'<span style="color:{tier_colour};font-weight:700;">'
                f'{item["confidence"]:.2f}</span>',
            ))
        self._paper_table(
            layout,
            ["Concerning", "Claim", "Source", "Method", "Items", "Confidence"],
            rows, ["left", "left", "left", "left", "right", "right"],
            [19, 15, 30, 18, 7, 11])
        self._paper_note(
            layout,
            "Confidence is a property of the method, not of the subject: an analyst "
            "assertion scores 1.00, a CSV row 0.95, a case-file field 0.90, AI document "
            "extraction 0.70, free-text extraction 0.60, tower co-location 0.55 and an "
            "inference 0.35. Independent sources combine; repeated rows within one file "
            "do not.")
