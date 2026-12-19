# HAND FOLLOW 1.5.3 · 手势作曲（HAND FOLLOW SOUND）

摄像头识别人手动作，把手势实时映射成钢琴/键盘声。手势音符落在当前和弦内音里，
和弦进行：**Cmaj7 → G7 → Am7 → Fmaj7**。

> 本机打包运行时（自带依赖，不要用系统 Python）：
> `C:\Users\west\AppData\Local\Programs\HandFollow\1.5.2\runtime\python.exe`

## 目录结构

```
handfollow_sound/
├── run.cmd                 # 双击启动（用自带 runtime pythonw）
├── app/
│   ├── main.py             # 主程序 / GUI / 手势-音符映射 / MIDI 联动
│   ├── audio.py            # 音频引擎：采样钢琴、合成器、鼓机、限幅、延迟
│   ├── camera.py          # MediaPipe 摄像头手势识别
│   ├── midiout.py          # winmm MIDI 输出（通道 0 旋律 / 通道 9 鼓）
│   ├── controller.py / core.py / visual.py / midifile.py / runninghub.py ...
│   ├── firmware/micropython/  # 机械手固件参考
│   └── models/            # hand_landmarker / gesture_recognizer / holistic .task
├── assets/
│   ├── music/classic/      # 经典分轨 mp3
│   ├── music/loops/       # 分轨循环采样（bass/ney/oud/perc/kick）
│   └── vj/                # VJ 视觉素材（mp4 / jpg）
├── docs/                  # 音乐提示词、双语演讲稿
├── tools/ffmpeg.exe        # 视频转码用（大二进制，未进 Git，见下方说明）
└── app/launch.ps1 / restart.ps1 / compile_check.ps1   # 辅助脚本
```

## 运行

```powershell
# 方式一：双击
run.cmd

# 方式二：命令行（带日志）
powershell -NoProfile -ExecutionPolicy Bypass -File app\launch.ps1

# 重启（先杀掉旧窗口再拉起）
powershell -NoProfile -ExecutionPolicy Bypass -File app\restart.ps1
```

依赖（已内置在上面的 runtime 里）：PySide6、mediapipe、opencv-python、numpy、sounddevice。

## 配置与日志（不在工程内）

`%LOCALAPPDATA%\HandFollow\`（即 `C:\Users\west\AppData\Local\HandFollow\`）：

- `音频设置.json`：AUDIO OUT 输出设备（当前 `{"device": 6}` = MME UMC OUT 1-4）
- `模型设置.json` / `摄像头设置.json`
- `连接日志.txt` / `运行日志.txt` / `vj_log.txt`

## 当前音频基线（干净钢琴）

- 固定钢琴场景（scene 0），不自动轮换音色；鼓机 / 情感层 / 伴奏 / JAZZ / 五指和弦默认关。
- 跳过 Windows GS Wavetable 软合成器，避免它从喇叭再发一层杂音；本地钢琴为唯一声源。
- 响度上限：`master_vol=0.62`，`master_ceiling=0.50`，起音 8ms 缓升防咔哒。
- 15 个音色场景见 `audio.py` 的 `SCENE_NAMES`。

## 素材与工具说明（未纳入 Git 的大文件）

- `assets/music/.cache/`：解码缓存 wav，可由原始素材再生，已忽略。
- `tools/ffmpeg.exe`：约 84MB，已忽略。需要时下载 Windows 静态构建 ffmpeg 放到 `tools/ffmpeg.exe`。
- `app/*.bak*`、`app/*.png`、`app/*.wav`、`app/*.log`：调试备份与截图，已忽略。

## 备用版本

- 纯网页版（MediaPipe + Web Audio）：`hand-jam.html`，本地起 `start-hand-jam.bat` → `127.0.0.1:8732`
- 线上 AI 作曲站：https://wildjam.waymate.vip

## 勿混淆

`C:\Users\west\AppData\Local\Programs\HandFollow\2.3.3\`、`1.5.2\app\` 是 ESP32 机械手骨跟随/烧录程序，**不是**本作曲项目。
