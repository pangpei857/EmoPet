"""Local editor for speaking-style persona profile and source-linked long-term memories."""
import re
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .long_term_memory import KINDS
from .persona_profile import EMOJI_LABELS, STYLE_PRESETS, VERBOSITY_LABELS


def _split_items(text):
    return [part.strip() for part in re.split(r'[;；\n]+', str(text or '')) if part.strip()]


class MemoryPanel(QWidget):
    persona_changed = Signal()

    def __init__(self, memory, persona=None):
        super().__init__()
        self.memory = memory
        self.persona = persona
        self.setWindowTitle('长期记忆与说话风格')
        self.resize(900, 620)
        layout = QVBoxLayout(self)

        if self.persona is not None:
            box = QGroupBox('猫咪画像与说话方式（实时影响 DeepSeek 回复与桌宠气泡）')
            form = QFormLayout(box)
            row1 = QHBoxLayout()
            self.name_edit = QLineEdit()
            self.name_edit.setMaxLength(24)
            self.name_edit.setPlaceholderText('怎么称呼你？比如：阿伟')
            row1.addWidget(self.name_edit, 1)

            self.style_combo = QComboBox()
            for key, (label, _) in STYLE_PRESETS.items():
                self.style_combo.addItem(label, key)
            row1.addWidget(QLabel('风格'))
            row1.addWidget(self.style_combo)

            self.verbosity_combo = QComboBox()
            for key, (label, _) in VERBOSITY_LABELS.items():
                self.verbosity_combo.addItem(label, key)
            row1.addWidget(QLabel('篇幅'))
            row1.addWidget(self.verbosity_combo)

            self.emoji_combo = QComboBox()
            for key, (label, _) in EMOJI_LABELS.items():
                self.emoji_combo.addItem(label, key)
            row1.addWidget(QLabel('表情'))
            row1.addWidget(self.emoji_combo)
            form.addRow('称呼与语气', row1)

            self.tone_edit = QLineEdit()
            self.tone_edit.setPlaceholderText('用分号分隔，例如：先给结论再展开；像工位同事一样聊，别太官方')
            form.addRow('说话细则', self.tone_edit)

            self.facts_edit = QLineEdit()
            self.facts_edit.setPlaceholderText('常驻个人背景与喜好，用分号分隔，例如：平时写Python；爱喝美式不加糖')
            form.addRow('记住的关于你', self.facts_edit)

            self.avoids_edit = QLineEdit()
            self.avoids_edit.setPlaceholderText('不喜欢的表达方式，用分号分隔，例如：不要长篇鸡汤；少用感叹号')
            form.addRow('避雷项', self.avoids_edit)

            ctrl = QHBoxLayout()
            self.auto_learn_check = QCheckBox('平时闲聊自动提炼长期记忆与说话风格')
            self.auto_learn_check.toggled.connect(self._toggle_auto_learn)
            ctrl.addWidget(self.auto_learn_check)
            ctrl.addStretch()
            self.save_persona_button = QPushButton('保存画像与风格')
            self.save_persona_button.setObjectName('primary')
            self.save_persona_button.clicked.connect(self.save_persona)
            ctrl.addWidget(self.save_persona_button)
            self.reset_style_button = QPushButton('恢复默认风格')
            self.reset_style_button.clicked.connect(self.reset_style)
            ctrl.addWidget(self.reset_style_button)
            form.addRow('', ctrl)
            self.persona_status = QLabel('')
            self.persona_status.setObjectName('muted')
            form.addRow('', self.persona_status)
            layout.addWidget(box)

        top = QHBoxLayout()
        self.enabled = QCheckBox('启用长期记忆')
        self.enabled.setChecked(memory.enabled)
        self.enabled.toggled.connect(self.toggle_enabled)
        top.addWidget(self.enabled)
        self.filter = QComboBox()
        self.filter.addItem('全部', None)
        for kind, label in KINDS.items():
            self.filter.addItem(label, kind)
        self.filter.currentIndexChanged.connect(self.refresh_data)
        top.addWidget(self.filter)
        refresh = QPushButton('刷新')
        refresh.clicked.connect(self.refresh_data)
        top.addWidget(refresh)
        layout.addLayout(top)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['类型', '主题', '内容', '状态', '更新时间', '来源'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        add = QHBoxLayout()
        self.new_preference = QLineEdit()
        self.new_preference.setPlaceholderText('输入你确认的学习偏好')
        add.addWidget(self.new_preference)
        button = QPushButton('新增偏好')
        button.clicked.connect(self.add_preference)
        add.addWidget(button)
        layout.addLayout(add)

        actions = QHBoxLayout()
        for label, callback in [
            ('编辑所选', self.edit_selected),
            ('标记已解决/完成', self.resolve_selected),
            ('恢复未解决', self.reopen_selected),
            ('删除所选', self.delete_selected),
            ('清空记忆', self.clear_memory),
        ]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        layout.addLayout(actions)

        note = QLabel('所有画像与记忆仅保存在本机。聊天时可直接对猫咪说“以后叫我… / 说话简短幽默点”，也可随时在此编辑或清空。')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.refresh_data()

    def _toggle_auto_learn(self, enabled):
        if self.persona is not None:
            self.persona.set_auto_learn(enabled)

    def refresh_persona(self):
        if self.persona is None:
            return
        d = self.persona.data
        self.name_edit.setText(d['user_name'])
        self.style_combo.setCurrentIndex(max(0, self.style_combo.findData(d['style_preset'])))
        self.verbosity_combo.setCurrentIndex(max(0, self.verbosity_combo.findData(d['verbosity'])))
        self.emoji_combo.setCurrentIndex(max(0, self.emoji_combo.findData(d['emoji_level'])))
        self.tone_edit.setText('；'.join(d['tone_notes']))
        self.facts_edit.setText('；'.join(d['user_facts']))
        self.avoids_edit.setText('；'.join(d['avoids']))
        self.auto_learn_check.blockSignals(True)
        self.auto_learn_check.setChecked(d['auto_learn'])
        self.auto_learn_check.blockSignals(False)

    def save_persona(self):
        if self.persona is None:
            return
        raw = dict(self.persona.data)
        raw['user_name'] = self.name_edit.text().strip()
        raw['style_preset'] = self.style_combo.currentData()
        raw['verbosity'] = self.verbosity_combo.currentData()
        raw['emoji_level'] = self.emoji_combo.currentData()
        raw['tone_notes'] = _split_items(self.tone_edit.text())
        raw['user_facts'] = _split_items(self.facts_edit.text())
        raw['avoids'] = _split_items(self.avoids_edit.text())
        raw['auto_learn'] = self.auto_learn_check.isChecked()
        self.persona.restore(raw)
        self.refresh_persona()
        self.persona_status.setText('画像与说话风格已保存，下一句聊天立即生效。')
        self.persona_changed.emit()

    def reset_style(self):
        if self.persona is None:
            return
        self.persona.reset_style()
        self.refresh_persona()
        self.persona_status.setText('已恢复默认温和风格（已记住的关于你的背景信息保持不变）。')
        self.persona_changed.emit()

    def toggle_enabled(self, enabled):
        self.memory.set_enabled(enabled)
        self.refresh_data()

    def refresh_data(self, *args):
        self.refresh_persona()
        self.enabled.blockSignals(True)
        self.enabled.setChecked(self.memory.enabled)
        self.enabled.blockSignals(False)
        rows = self.memory.items(self.filter.currentData())
        self.table.setRowCount(len(rows))
        for n, row in enumerate(rows):
            for column, value in enumerate((
                KINDS.get(row['kind'], row['kind']),
                row['topic'],
                row['content'],
                row['status'],
                row['updated_at'][:19],
                row['source'] + ' ' + ', '.join(row['source_ids']),
            )):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.ItemDataRole.UserRole, row['id'])
                self.table.setItem(n, column, cell)
        self.table.resizeColumnsToContents()

    def selected(self):
        row = self.table.currentRow()
        return self.memory.item(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)) if row >= 0 and self.table.item(row, 0) else None

    def add_preference(self):
        if self.memory.remember('preference', self.new_preference.text(), source='user'):
            self.new_preference.clear()
            self.refresh_data()

    def edit_selected(self):
        item = self.selected()
        if not item:
            return
        text, ok = QInputDialog.getMultiLineText(self, '编辑记忆', '内容', item['content'])
        if ok and self.memory.edit(item['id'], text):
            self.refresh_data()

    def resolve_selected(self):
        item = self.selected()
        if item and self.memory.set_status(item['id'], 'done' if item['kind'] == 'todo' else 'resolved'):
            self.refresh_data()

    def reopen_selected(self):
        item = self.selected()
        if item and self.memory.set_status(item['id'], 'open' if item['kind'] in {'todo', 'open_question'} else 'active'):
            self.refresh_data()

    def delete_selected(self):
        item = self.selected()
        if item and self.memory.forget(item['id']):
            self.refresh_data()

    def clear_memory(self):
        if QMessageBox.question(
            self,
            '清空记忆',
            '清空长期记忆？学习待办会保留。',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.memory.clear()
            self.refresh_data()
