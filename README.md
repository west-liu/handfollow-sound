# HAND FOLLOW 1.5.3 · 手势作曲（HAND FOLLOW SOUND）

摄像头识别人手动作，把手势实时映射成钢琴/键盘声。手势音符始终落在当前和弦内音里，
和弦进行：**Cmaj7 → G7 → Am7 → Fmaj7**。

## 功能

- MediaPipe 摄像头手势/关键点识别，手势位置与捏合映射到音高、音色与动态。
- 内置采样钢琴与多场景音色（15 种），鼓机、情感层、伴奏、JAZZ 即兴、五指和弦等可选叠加。
- MIDI 输出（通道 0 旋律 / 通道 9 鼓），可对接外部 MIDI 设备或 DAW。
- VJ 视觉分轨循环（mp4 / jpg）。

## 环境与运行

依赖见 `requirements.txt`：

```
PySide6
opencv-python
numpy
mediapipe
sounddevice
pyserial
mpremote
```

安装并启动：

```bash
pip install -r requirements.txt
python app/main.py
```

Windows 也可双击 `run.cmd`。

## 目录结构

```
handfollow_sound/
├── run.cmd                 # Windows 启动入口
├── app/
│   ├── main.py             # 主程序 / GUI / 手势-音符映射 / MIDI 联动
│   ├── audio.py            # 音频引擎：采样钢琴、合成器、鼓机、限幅、延迟
│   ├── camera.py           # MediaPipe 摄像头手势识别
│   ├── midiout.py          # winmm MIDI 输出
│   ├── controller.py / core.py / visual.py / midifile.py ...
│   ├── firmware/micropython/  # 机械手固件参考
│   └── models/             # hand_landmarker / gesture_recognizer / holistic .task
├── assets/
│   ├── music/classic/      # 经典分轨 mp3
│   ├── music/loops/         # 分轨循环采样
│   └── vj/                 # VJ 视觉素材
├── docs/                   # 音乐提示词、双语演讲稿
└── requirements.txt
```

## 音色与响度

- 默认钢琴场景，鼓机 / 情感层 / 伴奏 / JAZZ / 五指和弦默认关闭。
- 本地钢琴为唯一发声源；响度经过限幅（上限 0.50），起音缓升防止咔哒声。
- 全部 15 个音色场景见 `app/audio.py` 的 `SCENE_NAMES`。

## 未纳入 Git 的大文件

- `assets/music/.cache/`：解码缓存 wav，可由原始素材再生。
- `tools/ffmpeg.exe`：视频转码静态构建，约 84MB，需要时自行下载放到该目录。
- `app/*.bak*`、`app/*.png`、`app/*.wav`、`app/*.log` 为本地调试产物。
