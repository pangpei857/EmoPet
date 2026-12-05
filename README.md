# 猫咪学习搭子（EmoPet / MomoStudyPet）

一只常驻 Windows 桌面的**多模态学习陪伴猫咪桌宠**（PySide6 6.12）：拥有 24 fps 全身透明动画与三段式蜷睡动作，支持**零配置离线陪伴**、**免 API Key 接入本机大模型（Ollama / LM Studio）** 以及 **自定义云端 API**；集成了专注计时、快捷待办/日程提醒、本地视觉状态陪伴、本地叹气声学关怀与 QQ 音乐联动。

---

## 目录

- [快速开始](#快速开始)
- [桌宠交互与全身动画](#桌宠交互与全身动画)
- [聊天、指令与三种 AI 接入模式](#聊天指令与三种-ai-接入模式)
- [专注计时、待办日程与学习回顾](#专注计时待办日程与学习回顾)
- [本地视觉陪伴（可选）](#本地视觉陪伴可选)
- [本地叹气检测与语音功能（可选）](#本地叹气检测与语音功能可选)
- [QQ 音乐联动](#qq-音乐联动)
- [数据存储与隐私说明](#数据存储与隐私说明)
- [开发、素材更新与打包](#开发素材更新与打包)
- [项目结构](#项目结构)

---

## 快速开始

### 方式一：直接双击启动（推荐）
在项目根目录双击 **`启动桌宠.cmd`**。
- 若存在已打包版本 `dist-current/Momo/Momo.exe`，启动器会优先运行打包版（若检测到旧实例在运行，会先通过 `--quit` 优雅退出再启动新版）。
- 否则自动使用项目 `.venv` 虚拟环境启动。

### 方式二：源码环境运行（Python 3.12 · 64 位）
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
```

---

## 桌宠交互与全身动画

小猫使用 13 段 16:9 绿幕视频制作（`动作video/01.mp4`～`11.mp4` 及三段式蜷睡 `08a_rest_enter` / `08b_rest_loop` / `08c_rest_exit`），以 **24 fps 原生透明 WebP** + **48 Hz 定时节拍** + **双缓冲预乘 Alpha 平滑交叉淡入**渲染，全身、小爪子与卷尾完整呈现、零遮挡。

### 常用鼠标与快捷操作
- **脚下悬浮胶囊栏**：
  - **聊天**：打开/收起贴身悬浮的迷你快聊浮窗。
  - **待办**：打开/收起迷你待办浮窗（显示未完成数量，支持回车速记、一键勾选、一键开始专注）。
  - **开始专注**：打开陪伴中心专注页（专注中实时显示倒计时）。
- **分区抚摸互动**：点头部闭眼蹭头（`pet`）、点肚子缩爪（`poke`）、点尾巴回头摆尾（`tail`）；待机时眼睛随鼠标轻微追踪，悬停轻摇。
- **双击猫咪**：直接打开完整聊天面板。
- **拖拽与缩放**：左键按住拖动（靠边自动吸附，不误触点击）；滚轮以 10% 步进在 **70%–160%** 间缩放；右键菜单和托盘可锁定位置、开关气泡、置顶、切换尺寸或找回桌宠（跨 Windows 虚拟桌面也可拉回主屏）。
- **系统托盘**：单击托盘图标恢复桌宠，双击打开陪伴中心；主面板按 `Ctrl+Q` 退出，按 `Esc` 关闭气泡或浮窗。

### 全部 11 类互动动作（含三段式蜷睡）

| 动作 | 表现 | 触发方式 |
| :--- | :--- | :--- |
| 待机 (`idle`) | 坐姿自然眨眼、眼神跟随鼠标 | 默认状态与专注中 |
| 摸摸头 (`pet`) | 闭眼抬头蹭手 | 点击头部 |
| 戳肚子 (`poke`) | 缩起前爪好奇低看 | 点击肚子 |
| 碰尾巴 (`tail`) | 回头看并摆动尾巴 | 点击尾巴 |
| 关心 (`care`) | 轻探前爪表达关切 | 暂停/结束本轮、主动关怀 |
| 提醒 (`remind`) | 抬爪轻点提醒 | 计时结束、分心/手机提醒 |
| 鼓励 (`encourage`) | 双爪抬起加油打气 | 开始/继续专注、完成任务 |
| 蜷睡 (`rest`) | **三段式**：坐姿趴下 (`rest_enter`) → 呼吸循环小憩 (`rest`) → 醒来坐起 (`rest_exit`) | 休息计时或右键试播 |
| 走两步 (`walk`) | 侧身翘尾走动 | 右键 → 互动动作 |
| 伸懒腰 (`stretch`) | 前爪前伸大打哈欠 | 空闲待机随机播放 |
| 舔爪洗脸 (`groom`) | 抬爪舔毛洗脸 | 空闲待机随机播放 |

---

## 聊天、指令与三种 AI 接入模式

桌宠内置**三档渐进式聊天能力**，安装包不含大体积 LLM 权重，但**即使完全不配置 API Key，聊天功能也能直接使用**：

### 1. 轻量离线陪伴模式（默认开箱即用 · 0 配置）
未配置云端 API Key 且未连接本地大模型时，快聊浮窗与完整聊天面板自动工作在「轻量离线陪伴（免 API）」模式：
- **自然语言本地指令**（直接落库，均带**一键撤销回执**）：
  - 相对提醒：`30分钟后提醒我喝水`、`半小时后叫我休息`
  - 定时与重复提醒：`明天下午3点提醒我开组会`、`每天早上8点提醒我背单词`、`每周三下午2点开例会`
  - 待办管理：`记个待办 刷一套高数`、`今天有什么安排`、`这周日程`、`完成了 刷一套高数`、`删除待办 刷一套高数`
  - 专注控制与进度：`开始专注25分钟 背单词`、`今天学了多久`
  - 称呼与偏好：`以后叫我小K`、`记住我喜欢简短直接的回答`
- **离线任务拆解**：点击「拆分当前任务」也会按当前目标和计划时长生成可编辑的 3 步番茄学习计划表。
- **状态感知陪伴回复**：倾诉「好累」「卡住了」「走神了」「摸摸头」「晚安」等时，会结合你的称呼、当前专注进度给出猫咪回应与一键小起步按钮。

### 2. 本机离线大模型（免 API Key · 数据全程留本机）
适合不想申请云端 Key 或追求纯离线隐私的用户：
1. 在聊天面板切到 **模型配置**。
2. 点击 **检测本机 Ollama / 本地模型**（自动扫描本机 `11434` Ollama、`1234` LM Studio、`8080` llama.cpp 端口并填入已装模型），或在「服务预设」中选择本地模板。
3. **API Key 留空即可**，点 **保存并测试连接**，即可免 Key 使用完整流式问答、学习复盘与记忆提炼。
   - 如尚未安装 Ollama，下载后在终端运行 `ollama run qwen2.5:3b` 即可启动本机服务。

### 3. 自定义云端 API Key（满血解题 + 工具调用）
在 **模型配置** → **服务预设** 中可直接选择：
- **DeepSeek 官方**（`https://api.deepseek.com`）
- **硅基流动 SiliconFlow**（`https://api.siliconflow.cn/v1`，含多款免费模型）
- **智谱 BigModel**（`https://open.bigmodel.cn/api/paas/v4`，含免费模型）
- **自定义 OpenAI 兼容接口**

填入自己的 API Key 并点击 **保存并测试连接** 后，解锁深度解题、流式思考、多工具自动调用（批量建日程、修改/完成待办、即时更新猫咪说话风格与长期记忆，全部附带撤销按钮）以及 AI 学习复盘。API Key 使用 Windows DPAPI 本机加密保存，不写入普通设置或日志。

---

## 专注计时、待办日程与学习回顾

右键菜单或脚下胶囊栏可进入 **陪伴中心**（含 **专注 / 聊天 / 回顾** 三个页面）：

- **专注与休息**：输入任务并选择 15 / 25 / 45 分钟或自定义 1–120 分钟；支持暂停、继续、提前结束与中途休息（中途休息自动保留原任务和剩余时长，小猫进入三段式蜷睡；完整休息后才重置跨轮次连续学习累计）。
- **主动关怀与策略**：在 **陪伴设置** 可切换 **安静陪伴 / 适时关心 / 主动支持**，支持 **勿扰 10 分钟** 与跨轮次久学休息提醒（15–120 分钟可调）。
- **前台窗口辅助感知（可选，默认关闭）**：开启后仅在专注期间本机读取前台进程名与窗口标题判断学习/休闲状态，可自定义“学习相关”和“明确分心”关键词；不截屏、不记录按键、不保存窗口标题。
- **待办与日程**：支持普通待办与定时日程、提前提醒与每天/每周重复；到点弹出猫咪气泡和托盘通知（可直接点完成、10 分钟后再提醒、立刻专注或知道了）。
- **学习回顾与长期记忆**：记录每轮专注时长、行为时间线、提醒反馈与自动生成的本地事实小结；可手动查看、编辑、解决或删除长期学习记忆与个人画像。

---

## 本地视觉陪伴（可选）

摄像头功能**默认关闭**，开启后全部在独立子进程中于本机 CPU 运行，不阻塞桌宠动画，不保存或上传任何原始画面。

### 使用方法
1. 右键桌宠 → **视觉陪伴 · 摄像头**（或在专注页点击同名按钮）。
2. 选择摄像头与 **识别方案**，点击 **开启摄像头**（无摄像头时可用 **视频测试** 验证本地视频）。
3. 保持平常坐姿点击 **① 校准学习姿态与自然表情**（自动记录面部视角、中性双肩高度、肩宽与人脸宽度基线），再点击 **② 校准皱眉动作** 获取个性化阈值。

### 支持的视觉识别方案

| 识别方案 | 人体与手机检测 | 身体 / 头部姿态 | 适用场景 |
| :--- | :--- | :--- | :--- |
| **YOLO26s + RTMPose-s（推荐默认）** | YOLO26s + SAHI 躯干局部放大 | RTMPose-s 17 点人体骨骼 | 日常学习首选，兼顾小手机检出、体态检测与 CPU 耗时 |
| **YOLO26s + RTMPose-s + SemiUHPE（大侧角）** | YOLO26s + SAHI 躯干局部放大 | RTMPose-s + SemiUHPE 头部旋转角 | 摄像头侧放角度较大时推荐 |
| **YOLOv8s（轻量兼容）** | YOLOv8s 整帧检测 | 仅人体框 | 低配机器轻量兼容 |

### 视觉核心能力
- **15 Hz / 3 Hz 双轨异步**：MediaPipe FaceLandmarker（52 维 Blendshapes）+ HandLandmarker 最高 15 Hz；YOLO + RTMPose 最高 3 Hz；预览最高 30 fps 且自动丢弃积压旧帧。
- **手机使用防抖与双证据**：采用 3 帧 IoU 时序平滑桥接单帧闪烁；除 MediaPipe 手部关键点邻近外，在单手握机遮挡手指时自动启用 **COCO 手腕骨骼（9/10 号点）+ 视线向下/直接重叠** 双证据兜底。
- **17 点骨骼体态关怀**：复用中性校准基线，持续检测 **趴桌 / 驼背明显下沉**（即使低头伏案导致人脸短暂遮挡仍可识别）以及 **离屏幕过近**，并接入多模态状态融合给出温和关怀。
- **暗光自适应提亮**：夜间台灯或屏幕微光（平均亮度 `4–58`）下，推理前自动应用线程安全的 Gamma + CLAHE 提亮，不影响正常光照与预览画面，也不误放大镜头遮挡黑帧。
- **防误报保护**：主用户追踪、手机壳假脸过滤（见 [手机壳假脸修复说明](docs/phone-case-face-fix.md)）、多人入镜自动保守暂停、低头阅读/写题按学习模式动态放宽。

---

## 本地叹气检测与语音功能（可选）

- **语音输入与朗读**：
  - **离线语音输入（SenseVoice-Small INT8）**：点击「开始语音输入」使用 `sounddevice` 抗混叠录音，结束后由本机 `sherpa-onnx` + **SenseVoice-Small（INT8）** 在 ~150 ms 内离线转写中英文混说并自动加标点（识别文字填入输入框可编辑，不会自动发送）。模型（约 228 MB）**不塞进基础安装包**，首次点击时自动从国内高速镜像按需下载到 `%LOCALAPPDATA%\Momo\MomoStudyPet\models\sensevoice-small`。
  - **语音朗读**：支持手动朗读回复、自动朗读回复与主动关怀播报（Windows 本机中文语音）。
- **本地叹气检测（默认关闭）**：
  - 在 **陪伴设置** 开启，使用已转换的 **Surround Sound ONNX 模型 + 256 维个人声学 Embedding**（含抗混叠带限重采样，兼容 16 kHz / 44.1 kHz / 48 kHz 麦克风）。
  - 支持录制 4 秒个人叹气样本或导入 WAV（最多 8 段，仅本地保存特征向量，不保存原始录音）；电脑外放音乐/视频时自动抬高触发门槛；开启摄像头时自动结合唇动（拦截连续说话）与落肩动作辅助确认。
  - 独立测试工具：双击根目录 **`叹气检测测试.cmd`** 实时试测麦克风；离线 WAV 检测可用 `.\.venv\Scripts\python.exe tools\eval_sigh_wav.py 录音.wav --sensitivity sensitive`。
  - 模型与授权说明：[SURROUND-SOUND-NOTICE.md](assets/models/SURROUND-SOUND-NOTICE.md)。

---

## QQ 音乐联动

- 后台通过 PyWinRT 监听 QQ 音乐的 Windows 系统媒体会话（SMTC），**绝不误控浏览器或其他播放器**。
- QQ 音乐播放时，小猫脚下自动展开随缩放同步的音乐条（显示歌名、歌手及 **上一首 / 播放暂停 / 下一首**）；暂停 30 秒或关闭播放器后自动收起；右键 → **桌宠与高级设置 → QQ 音乐联动** 可手动恢复播放或关闭联动。
- 未注册系统会话时，自动回退为已确认的 QQ 音乐窗口控制 + 进程音频输出检测。

---

## 数据存储与隐私说明

所有用户数据均保存在本机 `%LOCALAPPDATA%\Momo\MomoStudyPet` 目录（不写入程序安装目录）：

| 文件 | 内容 |
| :--- | :--- |
| `settings.json` | 桌宠位置/缩放、专注偏好、视觉校准数值基线、模型配置（不含密钥） |
| `deepseek.key` | Windows DPAPI 本机加密保存的 API Key（与服务地址绑定） |
| `study_history.sqlite3` | 专注/休息记录、行为片段摘要、提醒反馈、学习小结 |
| `schedule.sqlite3` | 本地待办与日程（不同步外部日历） |
| `chat_history.sqlite3` | 本地对话历史与学习步骤计划 |
| `long_term_memory.sqlite3` | 长期学习记忆、个人画像与说话风格偏好 |
| `momo.log` / `momo-ui-hang.log` | 运行错误日志与主线程卡顿诊断堆栈 |

**隐私边界**：摄像头原始画面、面部关键点、原始麦克风录音与前台窗口标题均**不落盘、不上传**；仅在你主动配置了云端 API Key 且点击发送聊天/生成 AI 复盘时，才会把对应文字与你明确勾选的摘要发往你指定的模型服务。

---

## 开发、素材更新与打包

### 自动化测试与冒烟验证
```powershell
# 全量单元测试（341 项）
.\.venv\Scripts\python.exe -m unittest discover -s tests

# 各模块端到端冒烟验证
.\.venv\Scripts\python.exe main.py --smoke-test
.\.venv\Scripts\python.exe main.py --chat-smoke-test
.\.venv\Scripts\python.exe main.py --music-smoke-test
.\.venv\Scripts\python.exe main.py --vision-smoke-test --vision-profile yolo26_rtmpose
.\.venv\Scripts\python.exe main.py --companion-smoke-test
.\.venv\Scripts\python.exe main.py --upgrade-smoke-test
```

### 重新制作猫咪透明动画素材
将 16:9 绿幕视频（`01.mp4`～`11.mp4` 与 `08a_rest_enter.mp4` / `08b_rest_loop.mp4` / `08c_rest_exit.mp4`）放入 `动作video/` 后依次运行：
```powershell
.\.venv\Scripts\python.exe tools\prepare_cat_animations.py
.\.venv\Scripts\python.exe tools\prepare_cat_returns.py
```

### 打包 Windows 独立目录版
```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```
产物位于 `dist-current/Momo/Momo.exe`，分发绿色版时请携带完整 `Momo` 文件夹及其中第三方模型许可文件。模型来源、SHA256 校验与许可详见 [assets/models/NOTICE.md](assets/models/NOTICE.md) 和 [manifest.json](assets/models/manifest.json)；更多侧置摄像头与视觉验收细则见 [docs/主动陪伴与侧置摄像头.md](docs/主动陪伴与侧置摄像头.md)。

---

## 项目结构

- **`main.py`**：程序入口、单实例 `QLocalServer`、UI 卡顿看门狗与全套 `--*-smoke-test`。
- **桌宠与主界面**：`study_pet/ui.py`、`pikachu.py`（48 Hz 动作播放与三段式蜷睡状态机）、`cat_animation.py`、`quick_popups.py`（悬浮迷你快聊/待办卡片）、`virtual_desktop.py`。
- **对话、离线陪伴与记忆**：`study_pet/local_chat.py`（零模型离线陪伴与自然语言指令）、`desk_commands.py`、`chat_core.py`（服务商预设与本地环回校验）、`chat_network.py`（流式传输与本地模型探测）、`chat_ui.py`、`chat_tools.py`（带撤销回执的工具执行器）、`chat_store.py`、`persona_profile.py`、`long_term_memory.py`、`memory_extractor.py`、`secrets.py`。
- **专注、日程与学习复盘**：`study_pet/focus.py`、`schedule.py`、`schedule_ui.py`、`todo_list.py`、`storage.py`、`history.py`、`history_ui.py`、`summary_core.py`、`summary_service.py`。
- **视觉与多模态状态估计**：`study_pet/camera.py`、`camera_ui.py`、`vision_worker.py`、`vision_pipeline.py`（双轨异步 + 手机时序平滑）、`vision.py`（YOLO26s/v8s + SAHI + MediaPipe + 暗光提亮）、`vision_profiles.py`、`body_pose.py`（RTMPose-s）、`head_pose.py`（SemiUHPE）、`face_tracking.py`、`perception.py`、`vision_behavior.py`（含趴桌与离屏过近检测）、`activity_sensing.py`、`state_estimator.py`、`proactive.py`、`care_strategy.py`、`care_reflection.py`、`support_memory.py`。
- **声音与音乐**：`study_pet/surround_sound.py`、`personal_sigh.py`、`audio_sensing.py`、`sigh_test.py`、`sensevoice_asr.py`、`speech.py`、`music_core.py`、`music_native.py`、`music_service.py`、`music_ui.py`、`playback_meter.py`。
