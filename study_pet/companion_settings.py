"""Controls for local sensing, delivery and explicitly enabled memory."""

from datetime import timezone, timedelta

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from .care_strategy import MODE_LABELS
from .history import KIND_LABELS, RESPONSE_LABELS


class CompanionSettings(QDialog):
    mode_changed = Signal(str)
    audio_changed = Signal(bool)
    activity_changed = Signal(bool)
    activity_rules_changed = Signal(str, str)
    reading_changed = Signal(bool)
    audio_focus_only_changed = Signal(bool)
    sigh_sensitivity_changed = Signal(str)
    personal_sigh_requested = Signal()
    personal_sigh_record_requested = Signal()
    personal_sigh_clear_requested = Signal()
    personal_sigh_recorded = Signal(object, str)

    def __init__(self, memory, *, mode, audio, reading, learning_mode, activity=False,
                 activity_allow='', activity_distraction='',
                 audio_focus_only=True,sigh_sensitivity='balanced',parent=None):
        super().__init__(parent)
        self.memory = memory
        self.learning_mode = learning_mode
        self.setWindowTitle('陪伴设置')
        self.resize(520, 680)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.mode = QComboBox()
        for key, label in MODE_LABELS.items():
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(max(0, self.mode.findData(mode)))
        form.addRow('陪伴模式', self.mode)
        layout.addLayout(form)
        guide = QLabel('安静陪伴关闭主动关怀。适时关心使用默认间隔。主动支持允许更早询问，但仍尊重勿扰和反馈。')
        guide.setWordWrap(True)
        layout.addWidget(guide)
        self.audio = QCheckBox('开启本地麦克风叹气检测')
        self.audio.setChecked(audio)
        self.audio.setToolTip('本地分析；原始音频只在内存短暂保留，不保存、不上传。')
        self.audio_focus_only=QCheckBox('仅在专注计时中检测叹气')
        self.audio_focus_only.setChecked(audio_focus_only)
        self.sigh_sensitivity=QComboBox()
        for key,label in [('conservative','保守'),('balanced','均衡'),('sensitive','灵敏')]:
            self.sigh_sensitivity.addItem(label,key)
        self.sigh_sensitivity.setCurrentIndex(max(0,self.sigh_sensitivity.findData(sigh_sensitivity)))
        self.activity = QCheckBox('学习中感知前台窗口类别与键鼠停顿（辅助困惑/分心判断）')
        self.activity.setChecked(activity)
        self.activity.setToolTip('仅在本机内存中归类学习/休闲窗口与空闲秒数；不记录按键内容、不保存窗口标题。')
        self.activity_allow = QLineEdit(activity_allow)
        self.activity_allow.setPlaceholderText('例如：code.exe, 中国大学MOOC')
        self.activity_distraction = QLineEdit(activity_distraction)
        self.activity_distraction.setPlaceholderText('例如：steam.exe, 游戏直播')
        rules_hint = QLabel('按当前学习任务与窗口标题判断；多个应用名或标题片段用逗号分隔。允许规则优先；无法判断时不因窗口类别提醒。')
        rules_hint.setWordWrap(True)
        self.reading = QCheckBox('朗读主动关怀')
        self.reading.setChecked(reading)
        self.audio_status = QLabel('')
        self.audio_status.setWordWrap(True)
        self.activity_status = QLabel('')
        self.activity_status.setWordWrap(True)
        layout.addWidget(self.audio)
        layout.addWidget(self.audio_focus_only)
        sensitivity_row=QFormLayout();sensitivity_row.addRow('叹气检测灵敏度',self.sigh_sensitivity)
        layout.addLayout(sensitivity_row)
        self.personal_sigh_button = QPushButton('导入我的叹气样本')
        self.personal_sigh_record_button = QPushButton('录制我的叹气（4 秒）')
        self.personal_sigh_clear_button = QPushButton('清除个人叹气样本')
        self.personal_sigh_status = QLabel('')
        self.personal_sigh_status.setWordWrap(True)
        layout.addWidget(self.personal_sigh_button)
        layout.addWidget(self.personal_sigh_record_button)
        layout.addWidget(self.personal_sigh_clear_button)
        layout.addWidget(self.personal_sigh_status)
        layout.addWidget(self.audio_status)
        layout.addWidget(self.activity)
        rules_form = QFormLayout()
        rules_form.addRow('学习相关', self.activity_allow)
        rules_form.addRow('明确分心', self.activity_distraction)
        layout.addLayout(rules_form)
        layout.addWidget(rules_hint)
        layout.addWidget(self.activity_status)
        layout.addWidget(self.reading)
        self.remember = QCheckBox('在本机记住我的陪伴反馈')
        layout.addWidget(self.remember)
        note = QLabel('助手可根据不同学习轮次中的反馈减少同类打扰。关闭后暂停记录和使用。已有反馈可在此查看或清除。')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.preferences = QLabel('')
        self.preferences.setWordWrap(True)
        layout.addWidget(self.preferences)
        self.records = QPlainTextEdit()
        self.records.setReadOnly(True)
        self.records.setMinimumHeight(100)
        layout.addWidget(self.records, 1)
        actions = QHBoxLayout()
        clear = QPushButton('清除陪伴记忆')
        refresh = QPushButton('刷新')
        close = QPushButton('完成')
        for button in (clear, refresh, close):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.mode.currentIndexChanged.connect(lambda _: self.mode_changed.emit(self.mode.currentData()))
        self.audio.toggled.connect(self.audio_changed)
        self.audio_focus_only.toggled.connect(self.audio_focus_only_changed)
        self.sigh_sensitivity.currentIndexChanged.connect(
            lambda _:self.sigh_sensitivity_changed.emit(self.sigh_sensitivity.currentData()))
        self.personal_sigh_button.clicked.connect(self.personal_sigh_requested)
        self.personal_sigh_record_button.clicked.connect(self.personal_sigh_record_requested)
        self.personal_sigh_clear_button.clicked.connect(self.personal_sigh_clear_requested)
        self.activity.toggled.connect(self.activity_changed)
        self.activity_allow.editingFinished.connect(self.emit_activity_rules)
        self.activity_distraction.editingFinished.connect(self.emit_activity_rules)
        self.reading.toggled.connect(self.reading_changed)
        self.remember.toggled.connect(self.set_memory_enabled)
        clear.clicked.connect(self.clear_memory)
        refresh.clicked.connect(self.refresh_memory)
        close.clicked.connect(self.hide)
        self.refresh_memory()

    def emit_activity_rules(self):
        self.activity_rules_changed.emit(self.activity_allow.text(), self.activity_distraction.text())

    def set_memory_enabled(self, enabled):
        error = '' if self.memory.set_enabled(enabled) else self.memory.error
        self.refresh_memory()
        if error:
            self.records.setPlainText(error)

    def refresh_memory(self):
        self.remember.blockSignals(True)
        self.remember.setChecked(self.memory.enabled)
        self.remember.blockSignals(False)
        reduced = [KIND_LABELS[kind] for kind, preference in self.memory.preferences(self.learning_mode()).items()
                   if kind in KIND_LABELS and kind!='break_due' and preference.reduce_interruptions]
        self.preferences.setText('当前学习方式已减少：'+'、'.join(reduced) if reduced else '')
        self.preferences.setVisible(bool(reduced))
        zone = timezone(timedelta(hours=8))
        rows = [f'{row.observed_at.astimezone(zone):%m-%d %H:%M}  '
                f'{KIND_LABELS.get(row.kind, row.kind)} · {RESPONSE_LABELS.get(row.response, row.response)}'
                for row in self.memory.recent(limit=30)]
        self.records.setPlainText(self.memory.error or '\n'.join(rows) or '还没有保存陪伴反馈。')

    def clear_memory(self):
        confirm = QMessageBox.question(self, '清除陪伴记忆', '清除用于调整关怀的反馈记忆？学习记录和对话仍会保留。')
        if confirm == QMessageBox.StandardButton.Yes:
            error = '' if self.memory.clear() else self.memory.error
            self.refresh_memory()
            if error:
                self.records.setPlainText(error)
