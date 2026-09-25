"""
Standalone dialogs. None of these depend on MainWindow, so each is
self-contained: build the form, validate, hand back a plain dict via
get_data() (or, for ImportSourceDialog, a normalized record via
result_record).
"""

import json
import os
import subprocess
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QWidget, QLabel,
    QLineEdit, QComboBox, QPushButton, QDialogButtonBox, QMessageBox,
    QFileDialog, QApplication
)

import ai_providers
from style import P

try:
    from ingestion import SOURCE_TYPES
    HAS_INGESTION = True
except ImportError:
    HAS_INGESTION = False


class AddPersonDialog(QDialog):
    """Small form for manually adding a person: the 'create a new
    block' flow for entities that weren't pulled from an FIR."""

    def __init__(self, fir_numbers, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Person")
        self.setMinimumWidth(320)

        layout = QFormLayout(self)

        self.name_edit = QLineEdit()
        layout.addRow("Name*", self.name_edit)

        self.role_combo = QComboBox()
        self.role_combo.addItems(["Accused", "Victim"])
        layout.addRow("Role", self.role_combo)

        self.fir_combo = QComboBox()
        self.fir_combo.addItem("Unlinked / no case")
        self.fir_combo.addItems(fir_numbers)
        layout.addRow("Linked FIR", self.fir_combo)

        self.address_edit = QLineEdit()
        layout.addRow("Address", self.address_edit)

        self.phone_edit = QLineEdit()
        layout.addRow("Phone", self.phone_edit)

        self.aliases_edit = QLineEdit()
        layout.addRow("Aliases", self.aliases_edit)

        self.notes_edit = QLineEdit()
        layout.addRow("Notes / relation", self.notes_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def get_data(self):
        fir = self.fir_combo.currentText()
        return {
            "name": self.name_edit.text().strip(),
            "role": self.role_combo.currentText(),
            "fir": None if fir.startswith("Unlinked") else fir,
            "address": self.address_edit.text().strip(),
            "phone": self.phone_edit.text().strip(),
            "aliases": self.aliases_edit.text().strip(),
            "notes": self.notes_edit.text().strip(),
        }


class CaseDialog(QDialog):
    """Form for creating a new case or editing an existing one: one
    dialog for both, pre-filled when a case is passed in. Accused and
    victims are dynamic lists (add/remove rows) since a case can have
    any number of each."""

    def __init__(self, parent=None, case=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Case" if case else "New Case")
        self.setMinimumWidth(500)
        self._editing_fir = case["fir_number"] if case else None

        outer = QVBoxLayout(self)

        form = QFormLayout()
        self.fir_edit = QLineEdit(case["fir_number"] if case else "")
        self.district_edit = QLineEdit(case["district"] if case else "")
        self.ps_edit = QLineEdit(case["police_station"] if case else "")
        self.year_edit = QLineEdit(case["year"] if case else "")
        self.sections_edit = QLineEdit(", ".join(case["sections_of_law"]) if case else "")
        self.sections_edit.setPlaceholderText("e.g. 420, 467, 468 IPC")
        self.complainant_name_edit = QLineEdit(case["complainant"]["name"] if case else "")
        self.complainant_addr_edit = QLineEdit(case["complainant"]["address"] if case else "")

        form.addRow("FIR Number*", self.fir_edit)
        form.addRow("District", self.district_edit)
        form.addRow("Police Station", self.ps_edit)
        form.addRow("Year", self.year_edit)
        form.addRow("Sections of law", self.sections_edit)
        form.addRow("Complainant Name", self.complainant_name_edit)
        form.addRow("Complainant Address", self.complainant_addr_edit)
        outer.addLayout(form)

        outer.addWidget(self._section_label("Accused"))
        self.accused_rows_layout = QVBoxLayout()
        outer.addLayout(self.accused_rows_layout)
        add_accused_btn = QPushButton("+ Add Accused")
        add_accused_btn.clicked.connect(lambda: self._add_person_row(self.accused_rows_layout))
        outer.addWidget(add_accused_btn)

        outer.addWidget(self._section_label("Victims"))
        self.victim_rows_layout = QVBoxLayout()
        outer.addLayout(self.victim_rows_layout)
        add_victim_btn = QPushButton("+ Add Victim")
        add_victim_btn.clicked.connect(lambda: self._add_person_row(self.victim_rows_layout))
        outer.addWidget(add_victim_btn)

        if case:
            for a in case.get("accused", []):
                self._add_person_row(self.accused_rows_layout, a.get("name", ""), a.get("relation", ""))
            for v in case.get("victims", []):
                self._add_person_row(self.victim_rows_layout, v.get("name", ""), v.get("relation", ""))
        else:
            self._add_person_row(self.accused_rows_layout)
            self._add_person_row(self.victim_rows_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def _section_label(self, text):
        lab = QLabel(text)
        lab.setStyleSheet(f"font-weight: 700; color: {P.ACCENT}; margin-top: 10px;")
        return lab

    def _add_person_row(self, container_layout, name="", relation=""):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        name_edit = QLineEdit(name)
        name_edit.setPlaceholderText("Name")
        relation_edit = QLineEdit(relation)
        relation_edit.setPlaceholderText("Relation / notes")
        remove_btn = QPushButton("✕")
        remove_btn.setFixedWidth(28)
        remove_btn.setToolTip("Remove this row")

        row_layout.addWidget(name_edit, 2)
        row_layout.addWidget(relation_edit, 3)
        row_layout.addWidget(remove_btn)
        container_layout.addWidget(row)

        row.name_edit = name_edit
        row.relation_edit = relation_edit
        remove_btn.clicked.connect(lambda: self._remove_row(container_layout, row))

    def _remove_row(self, container_layout, row):
        container_layout.removeWidget(row)
        row.deleteLater()

    def _on_accept(self):
        if not self.fir_edit.text().strip():
            QMessageBox.warning(self, "Case", "FIR Number is required.")
            return
        self.accept()

    def _collect_rows(self, container_layout):
        people = []
        for i in range(container_layout.count()):
            item = container_layout.itemAt(i)
            row = item.widget() if item else None
            if row is None:
                continue
            name = row.name_edit.text().strip()
            if not name:
                continue
            relation = row.relation_edit.text().strip()
            people.append({"name": name, "relation": relation or "Unknown"})
        return people

    def get_data(self):
        return {
            "fir_number": self.fir_edit.text().strip(),
            "district": self.district_edit.text().strip(),
            "police_station": self.ps_edit.text().strip(),
            "year": self.year_edit.text().strip(),
            "sections_of_law": [s.strip() for s in self.sections_edit.text().split(",") if s.strip()],
            "complainant": {
                "name": self.complainant_name_edit.text().strip(),
                "address": self.complainant_addr_edit.text().strip(),
            },
            "accused": self._collect_rows(self.accused_rows_layout),
            "victims": self._collect_rows(self.victim_rows_layout),
        }


class ImportSourceDialog(QDialog):
    """Entry point for 'Import Data Source'. The source-type combo
    switches the input widget between a file picker (CSV sources) and a
    text box (unstructured text), then runs the matching adapter from
    ingestion.py and shows a found-X-entities/Y-events summary before
    the caller commits anything to the graph. Doesn't touch self.cases/
    self.graph itself: MainWindow.open_import_source_dialog() does the
    actual commit, same "review before it lands" pattern as the FIR
    extraction flow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Data Source")
        self.setMinimumWidth(480)
        self.result_record = None

        layout = QVBoxLayout(self)

        sub = QLabel(
            "Pick a source type, provide the file or text, then Preview. "
            "Nothing is added to the network until you confirm."
        )
        sub.setWordWrap(True)
        sub.setObjectName("SubHeader")
        layout.addWidget(sub)

        form = QFormLayout()
        self.source_combo = QComboBox()
        for key, meta in SOURCE_TYPES.items():
            self.source_combo.addItem(meta["label"], userData=key)
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        form.addRow("Source type", self.source_combo)
        layout.addLayout(form)

        # file-picker row (CSV sources)
        self.file_row = QWidget()
        file_row_layout = QHBoxLayout(self.file_row)
        file_row_layout.setContentsMargins(0, 0, 0, 0)
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("No file selected")
        self.file_path_edit.setReadOnly(True)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_file)
        file_row_layout.addWidget(self.file_path_edit)
        file_row_layout.addWidget(browse_btn)
        layout.addWidget(self.file_row)

        # text box (unstructured text source)
        self.text_edit = QLineEdit()  # single-line is enough for a short witness note;
        self.text_edit.setPlaceholderText("Paste witness statement / free-text notes here...")
        layout.addWidget(self.text_edit)

        preview_btn = QPushButton("Preview")
        preview_btn.clicked.connect(self._run_preview)
        layout.addWidget(preview_btn)

        self.preview_label = QLabel("")
        self.preview_label.setWordWrap(True)
        self.preview_label.setStyleSheet(f"color: {P.SUBTEXT}; font-size: 9pt; padding: 6px 0;")
        layout.addWidget(self.preview_label)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        self.buttons.button(QDialogButtonBox.Ok).setText("Add to Network")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._on_source_changed()

    def _current_source_key(self):
        return self.source_combo.currentData()

    def _on_source_changed(self):
        kind = SOURCE_TYPES[self._current_source_key()]["kind"]
        self.file_row.setVisible(kind == "file")
        self.text_edit.setVisible(kind == "text")
        self.preview_label.setText("")
        self.result_record = None
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select CSV File", "", "CSV Files (*.csv)")
        if path:
            self.file_path_edit.setText(path)
            self.preview_label.setText("")
            self.result_record = None
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)

    def _run_preview(self):
        key = self._current_source_key()
        meta = SOURCE_TYPES[key]
        adapter = meta["adapter"]

        try:
            if meta["kind"] == "file":
                path = self.file_path_edit.text().strip()
                if not path:
                    QMessageBox.warning(self, "Import Data Source", "Choose a file first.")
                    return
                record = adapter(path)
            else:
                text = self.text_edit.text().strip()
                if not text:
                    QMessageBox.warning(self, "Import Data Source", "Enter some text first.")
                    return
                record = adapter(text, source_label="Pasted text")
        except (RuntimeError, ValueError, OSError) as e:
            QMessageBox.critical(self, "Import Data Source", str(e))
            return
        except json.JSONDecodeError as e:
            QMessageBox.critical(
                self, "Import Data Source",
                f"Could not parse the model's response as JSON:\n\n{e}"
            )
            return

        self.result_record = record
        n_entities = len(record["entities"])
        n_events = len(record["events"])
        self.preview_label.setText(
            f"Found {n_entities} entit{'y' if n_entities == 1 else 'ies'} and "
            f"{n_events} relationship event{'s' if n_events != 1 else ''} in "
            f"{record['source_file']}. Click \"Add to Network\" to merge these in, "
            f"or Cancel to discard."
        )
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(n_entities > 0)


class AiSettingsDialog(QDialog):
    """Choose the provider, the model and the key, without leaving the app.

    The key is never written to disk. It is held in `ai_providers` for the
    life of the process, so it cannot leak through a backup, a screenshot of
    the data folder, or the archive this project is submitted as. Provider
    and model are remembered, since neither is secret.

    The model box is editable. Vendors rename and retire models faster than a
    hardcoded list tracks them, so the entries are a starting point: anything
    typed here is sent through as-is and fails with the vendor's own message
    if the key cannot reach it.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI Provider and Key")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        intro = QLabel(
            "The key is kept for this session only — it is never saved to disk. "
            "Your provider and model choice are remembered."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {P.SUBTEXT};")
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(8)

        self.provider_combo = QComboBox()
        for key in ai_providers.PROVIDER_ORDER:
            self.provider_combo.addItem(ai_providers.PROVIDERS[key].label, key)
        form.addRow("Provider", self.provider_combo)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        form.addRow("Model", self.model_combo)

        self.base_url_edit = QLineEdit()
        self.base_url_label = QLabel("Server URL")
        form.addRow(self.base_url_label, self.base_url_edit)

        key_row = QWidget()
        key_row_layout = QHBoxLayout(key_row)
        key_row_layout.setContentsMargins(0, 0, 0, 0)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("Paste the API key")
        self.show_key_btn = QPushButton("Show")
        self.show_key_btn.setCheckable(True)
        # Wide enough for the label at this display's 144 DPI plus the
        # stylesheet's padding: a fixed 64 clipped "Show" to "how".
        self.show_key_btn.setMinimumWidth(80)
        self.show_key_btn.toggled.connect(self._on_show_toggled)
        key_row_layout.addWidget(self.key_edit)
        key_row_layout.addWidget(self.show_key_btn)
        form.addRow("API key", key_row)

        layout.addLayout(form)

        self.notes_label = QLabel("")
        self.notes_label.setWordWrap(True)
        self.notes_label.setStyleSheet(f"color: {P.TEXT_FAINT}; font-size: 9pt;")
        layout.addWidget(self.notes_label)

        button_row = QWidget()
        button_row_layout = QHBoxLayout(button_row)
        button_row_layout.setContentsMargins(0, 0, 0, 0)
        test_btn = QPushButton("Test connection")
        test_btn.clicked.connect(self._test_connection)
        forget_btn = QPushButton("Forget key")
        forget_btn.setToolTip("Drop the key from memory without closing the app.")
        forget_btn.clicked.connect(self._forget_key)
        button_row_layout.addWidget(test_btn)
        button_row_layout.addWidget(forget_btn)
        button_row_layout.addStretch(1)
        layout.addWidget(button_row)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(f"color: {P.SUBTEXT}; font-size: 9pt;")
        layout.addWidget(self.status_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Use this")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        current = ai_providers.active()
        index = self.provider_combo.findData(current["provider"])
        self.provider_combo.setCurrentIndex(max(index, 0))
        self._on_provider_changed()
        self.model_combo.setCurrentText(current["model"])
        self.base_url_edit.setText(current["base_url"])
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        self._refresh_status()

    # -- state -------------------------------------------------------------

    def _current_provider(self):
        return self.provider_combo.currentData()

    def _on_show_toggled(self, shown):
        self.key_edit.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        self.show_key_btn.setText("Hide" if shown else "Show")

    def _on_provider_changed(self):
        spec = ai_providers.PROVIDERS[self._current_provider()]
        self.model_combo.clear()
        self.model_combo.addItems(spec.models)
        self.model_combo.setCurrentText(spec.default_model)

        is_custom = spec.key == "openai_compatible"
        self.base_url_label.setVisible(is_custom)
        self.base_url_edit.setVisible(is_custom)
        self.base_url_edit.setText(spec.base_url if is_custom else "")

        notes = []
        if spec.notes:
            notes.append(spec.notes)
        # Only when the provider's own note has not already said it: OpenAI's
        # does, and printing both produced two lines of PDF warning that
        # overflowed the panel.
        if not spec.supports_pdf and "PDF" not in spec.notes:
            notes.append("Cannot read PDFs — FIR extraction needs an image with this provider.")
        if spec.key_url:
            notes.append(f"Keys: {spec.key_url}")
        notes.append("Model names change often; the list is a starting point — "
                     "you can type any model your key can reach.")
        # One note per line. Joined with spaces they run together into a
        # paragraph where the PDF caveat, the one note that changes what can
        # be done, is indistinguishable from the boilerplate.
        self.notes_label.setText("\n".join(notes))
        self._refresh_status()
        # Providers carry different numbers of caveats, so the panel has to
        # grow with them. Without this the dialog keeps whatever height the
        # first provider needed and the longest note set is clipped mid-line.
        self.adjustSize()

    def _refresh_status(self):
        """Say where a key would come from if the field is left empty.

        The environment variable stays supported, so a key already exported
        as GEMINI_API_KEY is reported as found rather than asked for again.
        """
        provider = self._current_provider()
        env_value, env_name = ai_providers.env_key_for(provider)
        active = ai_providers.active()

        if env_value:
            self.status_label.setText(
                f"{env_name} is set in the environment and will be used if you "
                f"leave the key field empty."
            )
        elif active["provider"] == provider and active["configured"]:
            self.status_label.setText("A key is already held for this session.")
        else:
            spec = ai_providers.PROVIDERS[provider]
            self.status_label.setText(
                f"No key yet. Paste one above, or set {spec.env_vars[0]} before launching."
            )

    # -- actions -----------------------------------------------------------

    def _apply(self):
        ai_providers.set_credentials(
            self._current_provider(),
            self.model_combo.currentText(),
            api_key=self.key_edit.text(),
            base_url=self.base_url_edit.text(),
        )

    def _test_connection(self):
        """Apply, then make one real round trip.

        The test has to run against the live settings, so the form is
        committed to `ai_providers` first. Nothing reaches disk until the
        dialog is accepted.
        """
        self._apply()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.status_label.setText("Testing...")
        QApplication.processEvents()
        try:
            message = ai_providers.test_connection()
            self.status_label.setText(message)
        except Exception as exc:
            self.status_label.setText(ai_providers.mask(str(exc)))
        finally:
            QApplication.restoreOverrideCursor()

    def _forget_key(self):
        self.key_edit.clear()
        ai_providers.clear_key()
        self._refresh_status()
        if not ai_providers.is_ready():
            self.status_label.setText("Key forgotten. AI features are switched off "
                                      "until a new key is entered.")

    def accept(self):
        self._apply()
        ai_providers.save_preferences()   # provider and model only, never the key
        super().accept()


class CallRecordingDialog(QDialog):
    """What a call recording belongs to, asked once before transcribing.

    The case and the person are independent and both optional. A recording
    often arrives before anyone knows whose voice it is, so filing it
    against nothing and returning to it later is a legitimate state.
    """

    NONE_CASE = "— no case —"
    NONE_PERSON = "— not linked to a person —"

    def __init__(self, default_title, fir_numbers, people, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Call Recording")
        self.setMinimumWidth(400)

        layout = QFormLayout(self)

        self.title_edit = QLineEdit(default_title)
        layout.addRow("Title*", self.title_edit)

        self.case_combo = QComboBox()
        self.case_combo.addItem(self.NONE_CASE)
        self.case_combo.addItems(list(fir_numbers))
        layout.addRow("Case", self.case_combo)

        self.person_combo = QComboBox()
        self.person_combo.setEditable(True)   # a voice may not be on file yet
        self.person_combo.addItem(self.NONE_PERSON)
        self.person_combo.addItems(list(people))
        layout.addRow("Person", self.person_combo)

        note = QLabel(
            "The recording is transcribed in the language it was spoken in, "
            "with an English translation beside it. Speakers are numbered, "
            "not named.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {P.SUBTEXT}; font-size: 9pt;")
        layout.addRow(note)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _on_accept(self):
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Import Call Recording",
                                "Give the recording a title.")
            return
        self.accept()

    def get_data(self):
        case_no = self.case_combo.currentText()
        person = self.person_combo.currentText().strip()
        return {
            "title": self.title_edit.text().strip(),
            "case_no": None if case_no == self.NONE_CASE else case_no,
            "person": None if person in ("", self.NONE_PERSON) else person,
        }


class FaceCompareDialog(QDialog):
    """Two photos in, a similarity score out.

    A standalone matching tool, not a merge flow: it never touches the case
    file, the entity store or the merge-decision ledger. See
    core/face_match.py for the mechanism. The result is read and acted on by
    hand; it is not yet wired into core/resolution.py's review queue.
    """

    _PREVIEW = 140

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare Faces")
        self.setMinimumWidth(420)
        self._path_a = None
        self._path_b = None

        layout = QVBoxLayout(self)

        previews = QHBoxLayout()
        self.preview_a = self._make_preview()
        self.preview_b = self._make_preview()
        previews.addWidget(self.preview_a)
        previews.addWidget(self.preview_b)
        layout.addLayout(previews)

        browse_row = QHBoxLayout()
        browse_a = QPushButton("Browse Photo A…")
        browse_a.clicked.connect(lambda: self._browse("a"))
        browse_b = QPushButton("Browse Photo B…")
        browse_b.clicked.connect(lambda: self._browse("b"))
        browse_row.addWidget(browse_a)
        browse_row.addWidget(browse_b)
        layout.addLayout(browse_row)

        self.result_label = QLabel("Choose two photos, then Compare.")
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet(f"color: {P.SUBTEXT}; padding-top: 4px;")
        layout.addWidget(self.result_label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.compare_btn = QPushButton("Compare")
        self.compare_btn.setDefault(True)
        self.compare_btn.clicked.connect(self._compare)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        button_row.addWidget(self.compare_btn)
        button_row.addWidget(close_btn)
        layout.addLayout(button_row)

    def _make_preview(self):
        label = QLabel("No photo")
        label.setFixedSize(self._PREVIEW, self._PREVIEW)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(
            f"background-color: {P.PANEL_BG}; border: 1px dashed {P.BORDER}; "
            f"border-radius: 3px; color: {P.TEXT_FAINT};")
        return label

    def _browse(self, which):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Photo", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        label = self.preview_a if which == "a" else self.preview_b
        pix = QPixmap(path)
        if pix.isNull():
            label.setText("Could not\nload image")
        else:
            label.setPixmap(pix.scaled(
                self._PREVIEW, self._PREVIEW,
                Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            label.setText("")
        if which == "a":
            self._path_a = path
        else:
            self._path_b = path
        self.result_label.setText("Choose two photos, then Compare.")
        self.result_label.setStyleSheet(f"color: {P.SUBTEXT}; padding-top: 4px;")

    def _compare(self):
        if not self._path_a or not self._path_b:
            self.result_label.setText("Choose both photos first.")
            return

        self.result_label.setText("Comparing…")
        self.result_label.setStyleSheet(f"color: {P.SUBTEXT}; padding-top: 4px;")
        QApplication.processEvents()   # paint "Comparing..." before the model runs

        # Run in a SEPARATE PROCESS, not an in-process import. insightface
        # pulls in onnxruntime/opencv, and importing those after a
        # QApplication already exists segfaults this process: a reproduced
        # native-library conflict, not a Python exception. A subprocess
        # never loads Qt at all, so the conflict never arises.
        root = os.path.dirname(os.path.abspath(__file__))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "core.face_match",
                 self._path_a, self._path_b, "--plain"],
                cwd=root, capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            self.result_label.setText("Timed out comparing those photos.")
            self.result_label.setStyleSheet("color: #C0504D; padding-top: 4px;")
            return
        finally:
            QApplication.restoreOverrideCursor()

        line = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout else ""
        if line.startswith("ERROR"):
            self.result_label.setText(f"Could not compare: {line[6:].strip()}")
            self.result_label.setStyleSheet("color: #C0504D; padding-top: 4px;")
            return
        if not line.startswith(("MATCH", "NOMATCH")):
            detail = (proc.stderr or "unknown error").strip().splitlines()[-1:]
            self.result_label.setText(
                "Face matching isn't available on this machine"
                + (f": {detail[0]}" if detail else ".") +
                "\nRun: pip install insightface onnxruntime opencv-python-headless")
            self.result_label.setStyleSheet("color: #C0504D; padding-top: 4px;")
            return

        kind, value = line.split()
        similarity = float(value)
        matched = kind == "MATCH"

        if matched:
            self.result_label.setText(
                f"MATCH — similarity {similarity:.2f}. This is a proposal for "
                f"an analyst to act on, not an automatic identification.")
            self.result_label.setStyleSheet("color: #4F8A5B; padding-top: 4px; font-weight: 600;")
        else:
            self.result_label.setText(f"No match — similarity {similarity:.2f}.")
            self.result_label.setStyleSheet(f"color: {P.SUBTEXT}; padding-top: 4px;")
