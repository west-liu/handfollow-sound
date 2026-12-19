from pathlib import Path
import datetime, json, math, os, sys, threading, time, traceback
VERSION='1.5.3'
ROOT=Path(__file__).resolve().parent
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
DATA=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'HandFollow'
DATA.mkdir(parents=True,exist_ok=True)
if sys.stdout is None: sys.stdout=open(DATA/'运行日志.txt','a',encoding='utf-8',buffering=1)
if sys.stderr is None: sys.stderr=sys.stdout
from PySide6 import QtCore, QtGui, QtWidgets, QtNetwork
from core import Motion, CHAINS, SIDES, endpoint_config
from controller import Link
from camera import Camera
from audio import Synth, NAMES, SCENE_NAMES, MUSIC_DIR, TRACK_DIR
import sounddevice as sd
from midiout import MidiEngine, list_ports, FINGER_NOTES, chord_quality, root_from_y
from midifile import Recorder
from visual import VisualizerWindow

EFFECT_DESC={'TAPE STOP':'唱盘刹车，播放头减速','RISER':'低频消失 + 混响推满','BASS KILL':'低频被削掉',
             'GATE':'7Hz 节奏切碎','EQ KILL':'中频被抽空','DELAY THROW':'回声甩尾','BEAT REPEAT':'切片循环',
             'SOLO':'叠加一段旋律即兴演奏','CHORD STAB':'和弦重击','DRUM FILL':'军鼓滚奏加花',
             'FILTER SWEEP':'共振滤波扫频，手越高越亮','ROCK':'摇滚失真 + 闷音断奏','HIP-HOP':'重低 Sub + 半速切碎',
             'JAZZ':'爵士合唱暖音，柔化暗色','CLASSICAL':'大厅混响 + 管弦起伏',
             'FILTER':'共振扫频，手越高越亮','DRIVE':'轻过载，加脏不加噪','BASS':'低频加重 240–640Hz',
             'CHORUS':'合唱加宽，声音变暖变飘','HALL':'大厅混响，尾音铺开',
             'PERC':'打击分轨，节奏更密','GROOVE':'鼓 + 贝斯一起走，律动成型',
             'OUD':'乌德琴旋律分轨','FULL':'五轨全开，最满'}
GENRE_META={1:('BASS','#6EC1FF'),2:('PERC','#FF6E4D'),3:('GROOVE','#B6FF3B'),4:('OUD','#FFD84D'),5:('FULL','#C9A7FF')}

# 伴奏和弦表：8 小节循环（Cmaj7 → G7 → Am7 → Fmaj7），四个都是七和弦，爵士味
ACC_PATS=(('Cmaj7',(60,64,67,71)),('G7',(55,59,62,65)),('Am7',(57,60,64,67)),('Fmaj7',(53,57,60,65)))

def events_to_notes(evs):
    """把 note_on/note_off 事件配对成 (起始秒, 音高, 时长) 供钢琴卷帘绘制。"""
    out=[]; on={}
    for t,st,d1,d2 in sorted(evs,key=lambda e:e[0]):
        hi=st&0xF0
        if hi==0x90 and d2>0:
            on.setdefault(d1,[]).append(t)
        elif hi==0x80 or (hi==0x90 and d2==0):
            if on.get(d1):
                t0=on[d1].pop(0); out.append((t0,d1,max(0.05,t-t0)))
    return out
TRACK_META={4:('WARM','#6EC1FF'),1:('BRIGHT','#FF8A3B'),5:('WIDE','#B6FF3B'),2:('PUNCH','#FFD84D'),3:('DEEP','#C9A7FF')}
# PLAY TRACK 里手指数 → 实际使用的效果引擎编号（1 WARM 2 BRIGHT 3 WIDE 4 PUNCH 5 DEEP）
FINGER2G={1:4,2:1,3:5,4:2,5:3}

class Window(QtWidgets.QMainWindow):
    def __init__(self, demo=False):
        super().__init__(); self.setWindowTitle(f'HAND FOLLOW {VERSION} · LIVE MIDI + VJ')
        screen=QtWidgets.QApplication.primaryScreen().availableGeometry()
        self.resize(min(1240,screen.width()-40),min(900,screen.height()-40))
        self.setMinimumSize(min(1000,screen.width()-40),min(640,screen.height()-40))
        self.setWindowIcon(QtGui.QIcon(str(ROOT/'app.ico')))
        self.demo=demo; self.settings={'zero':['2417']*4,'fist':['1917']*4}
        self.settings_file=DATA/'舵机端点.json'
        try:
            saved=json.loads(self.settings_file.read_text(encoding='utf-8'))
            endpoint_config(saved['zero'],saved['fist']); self.settings=saved
        except FileNotFoundError: self.settings_file.write_text(json.dumps(self.settings),encoding='utf-8')
        except Exception: self.log('设置文件无效；使用配套机械手的默认值')
        self.motion=Motion(); self.link=Link(self.motion,self.settings,self.log)
        self.camera=None; self.last_frame=-1; self.last_preview=-1; self.last_ui=0; self.update_thread=None; self.update_result=None; self._sweep_t=0.0
        self.restarting_at=None;self.last_ports=0;self.port_devices=[]
        self.camera_settings={'index':-1,'backend':'auto'}
        self.camera_settings_file=DATA/'摄像头设置.json'
        try:
            saved=json.loads(self.camera_settings_file.read_text(encoding='utf-8'))
            if saved.get('index') in range(-1,6) and saved.get('backend') in ('auto','msmf','dshow'):
                self.camera_settings=saved
        except (OSError,ValueError):pass
        # 识别模型：默认手部 21 点，可在界面上切换
        self.model_settings={'model':'hand_landmarker.task'}
        self.model_settings_file=DATA/'模型设置.json'
        try:
            saved=json.loads(self.model_settings_file.read_text(encoding='utf-8'))
            if saved.get('model') and (ROOT/'models'/saved['model']).exists():
                self.model_settings=saved
        except (OSError,ValueError):pass
        # 音频输出设备：可在界面切换到声卡/内置喇叭
        self.audio_settings={'device':None}
        self.audio_settings_file=DATA/'音频设置.json'
        try:
            saved=json.loads(self.audio_settings_file.read_text(encoding='utf-8'))
            self.audio_settings={'device':saved.get('device')}
        except (OSError,ValueError):pass
        self.rgb=None
        self._fist_prev=False; self._last_fist_t=0.0
        self._was_present=False; self._present_since=0.0; self._last_throw_t=0.0
        self._vx=0.0; self._wx=0.0; self._wx_t=0.0; self._ext_cache=2; self._scratch_frames=0
        self.synth=Synth(); self.midi=MidiEngine(); self.visual=VisualizerWindow()
        self.synth.drama = 1.0
        self.synth.perf_enabled = False   # 默认 PLAY TRACK：不额外发声
        self.synth.enabled=False; self.synth.drums_enabled=False; self.synth.music_on=False
        self.synth.output_device=self.audio_settings['device']
        self.make_ui(); self._sync_perf_buttons(); self.refresh_ports()
        # 干净钢琴基线：固定钢琴场景，关闭一切叠加/噪音/离调层
        self.synth.set_scene(0)
        self.scene_box.blockSignals(True); self.scene_box.setCurrentIndex(1); self.scene_box.blockSignals(False)
        self.synth.emotion_on=False; self.synth.music_on=False; self.synth.drums_enabled=False
        self.synth.perf_enabled=False
        self._jazz=False; self._fingers_on=False; self._acc_on=False
        self.synth.output_device=self.audio_out.currentData()   # 用下拉解析后的实际输出口
        self.live_on.setChecked(True)   # PLAY MODE 必须有一个选中，默认 FREE PLAY（原 LIVE）
        if not self.synth.start(): self.log(self.synth.error)
        self.log(f'音频输出设备: {self.audio_out.currentText()}')
        self.timer=QtCore.QTimer(self); self.timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.timer.setInterval(20); self.timer.timeout.connect(self.tick); self.timer.start()
        self.log(f'APP START version={VERSION} platform={sys.platform} python={sys.version.split()[0]}')
        if not demo:self.launch_camera()
    def log(self,text):
        with (DATA/'连接日志.txt').open('a',encoding='utf-8') as f:
            f.write(datetime.datetime.now().astimezone().isoformat()+' '+text+'\n')
    def button(self,title,fn,primary=False):
        b=QtWidgets.QPushButton(title); b.clicked.connect(lambda:self.perform(fn))
        if primary: b.setProperty('primary',True)
        return b
    def label(self,text,style=''):
        w=QtWidgets.QLabel(text); w.setWordWrap(True)
        if style: w.setStyleSheet(style)
        return w
    def make_ui(self):
        self.setStyleSheet('''QMainWindow,QWidget{background:#0E1116;color:#E6EAF0;font-family:"Microsoft YaHei UI";font-size:14px;}
        QScrollArea{background:#0E1116;border:0;}
        QGroupBox{background:#161B22;border:1px solid #232A33;border-radius:14px;margin-top:12px;padding:10px;}
        QGroupBox::title{subcontrol-origin:margin;left:14px;padding:0 6px;color:#A9B4C4;font-weight:600;}
        QPushButton{background:#1E242D;color:#DCE3EE;border:1px solid #2A323D;border-radius:9px;padding:5px 12px;min-height:18px;}
        QPushButton:hover{background:#262F3A;border-color:#3A4553;}
        QPushButton:pressed{background:#171C24;}
        QPushButton:disabled{color:#5D6776;background:#151A21;border-color:#222A34;}
        QPushButton[primary="true"]{background:#3C7DFF;border:1px solid #3C7DFF;color:white;}
        QPushButton[primary="true"]:hover{background:#4B89FF;}
        QPushButton[primary="true"]:disabled{background:#24344F;border-color:#24344F;color:#7C8BA3;}
        QComboBox,QSpinBox{background:#11161D;border:1px solid #2A323D;border-radius:9px;padding:7px 10px;color:#DCE3EE;}
        QComboBox:hover{border-color:#3A4553;}
        QComboBox::drop-down{border:0;width:22px;}
        QComboBox QAbstractItemView{background:#11161D;border:1px solid #2A323D;color:#DCE3EE;selection-background-color:#26303C;selection-color:#FFFFFF;outline:0;}
        QCheckBox{color:#DCE3EE;spacing:8px;}
        QSlider::groove:horizontal{height:4px;background:#232A33;border-radius:2px;}
        QSlider::sub-page:horizontal{background:#3C7DFF;border-radius:2px;}
        QSlider::handle:horizontal{background:#DCE3EE;width:14px;margin:-5px 0;border-radius:7px;}
        QProgressBar{border:1px solid #232A33;background:#141A21;border-radius:7px;text-align:center;min-height:18px;color:#A9B4C4;}
        QProgressBar::chunk{background:#3C7DFF;border-radius:6px;}
        QScrollBar:vertical{background:#0E1116;width:10px;margin:0;}
        QScrollBar::handle:vertical{background:#2A323D;border-radius:5px;min-height:28px;}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}''')
        self.setStyleSheet(self.styleSheet()+'''
QMainWindow,QWidget{background:#07070A;color:#EDEFF5;font-family:"Bahnschrift","Segoe UI";}
QGroupBox{background:#0F0F14;border:1px solid #1E1E28;border-radius:12px;}
QGroupBox::title{subcontrol-origin:margin;left:14px;padding:0 6px;color:#7C8698;letter-spacing:2px;font-size:11px;font-weight:700;}
QPushButton{background:#14141B;border:1px solid #262633;border-radius:8px;color:#DDE2EC;font-weight:600;}
QPushButton:hover{background:#1B1B25;border-color:#3A3A4D;}
QPushButton[primary="true"]{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #B6FF3B,stop:1 #22E6C8);border:1px solid #B6FF3B;color:#07070A;}
QPushButton[primary="true"]:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #C7FF5C,stop:1 #3BF0D6);}
QCheckBox{color:#C7CDDA;spacing:9px;}
QSlider::sub-page:horizontal{background:#B6FF3B;}
QSlider::handle:horizontal{background:#B6FF3B;width:12px;margin:-4px 0;border-radius:6px;}
QProgressBar::chunk{background:#B6FF3B;}
QComboBox,QSpinBox{background:#0B0B10;border:1px solid #262633;border-radius:8px;}
QScrollBar::handle:vertical{background:#242432;}
''')
        central=QtWidgets.QWidget(); central.setMinimumSize(1000,540); self.setCentralWidget(central)
        root=QtWidgets.QHBoxLayout(central); root.setContentsMargins(16,10,16,6); root.setSpacing(14)
        left=QtWidgets.QVBoxLayout(); root.addLayout(left,3)
        left.addWidget(self.label('HAND//FOLLOW','font-size:34px;font-weight:800;color:#F4F7FB;letter-spacing:3px;'))
        bar=QtWidgets.QFrame(); bar.setFixedSize(64,3); bar.setStyleSheet('background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #B6FF3B,stop:1 #22E6C8);border-radius:1px;')
        left.addWidget(bar)
        left.addWidget(self.label('REAL-TIME GESTURE CONTROL FOR YOUR AUDIO','font-size:12px;color:#8B95A7;letter-spacing:1.6px;'))
        self.preview=QtWidgets.QLabel('STARTING CAMERA…' if not self.demo else 'CAMERA PREVIEW'); self.preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(540,280); self.preview.setStyleSheet('background:#0B0F14;color:#7C8798;border:1px solid #232A33;border-radius:14px;')
        left.addWidget(self.preview,1)
        cameras=QtWidgets.QHBoxLayout();left.addLayout(cameras)
        self.camera_select=QtWidgets.QComboBox();self.camera_select.addItem('AUTO CAMERA',-1)
        for i in range(6):self.camera_select.addItem(f'CAMERA {i+1}',i)
        self.camera_select.setCurrentIndex(self.camera_select.findData(self.camera_settings['index']))
        self.camera_mode=QtWidgets.QComboBox()
        for title,value in [('AUTO','auto'),('MSMF','msmf'),('DSHOW','dshow')]:self.camera_mode.addItem(title,value)
        self.camera_mode.setCurrentIndex(self.camera_mode.findData(self.camera_settings['backend']))
        self.retry=self.button('RETRY CAMERA',self.restart_camera)
        self.model_select=QtWidgets.QComboBox()
        # 直接扫描 models 目录，选项名和文件名一一对应
        MODEL_DESC={'hand_landmarker.task':'手部 21 点 · 手指/手腕（推荐）',
                    'gesture_recognizer.task':'手势识别 · 握拳/张开',
                    'holistic_landmarker.task':'全身 · 脸+双手+姿态'}
        for f in sorted((ROOT/'models').glob('*.task')):
            self.model_select.addItem(f'{f.name} — {MODEL_DESC.get(f.name,"自定义模型")}',f.name)
        self.model_select.setCurrentIndex(max(0,self.model_select.findData(self.model_settings['model'])))
        self.model_select.setMinimumWidth(250)
        self.model_select.setToolTip(
            '手部 21 点：每只手 21 个关键点，用来算手指弯曲、手指数、手腕位置。最快，演出用这个。\n'
            '手势识别：在手部关键点基础上，额外识别握拳/张开/点赞等 7 类手势，稍慢。\n'
            '（Holistic 全身模型需要更高版本 mediapipe，当前 0.10.32 不支持）')
        cameras.addWidget(self.camera_select,1);cameras.addWidget(self.camera_mode,1);cameras.addWidget(self.retry)
        # 模型选择单独一行，避免被挤到窗口外
        model_row=QtWidgets.QHBoxLayout()
        model_row.addWidget(self.label('识别模型','font-size:12px;color:#8B95A7;'))
        model_row.addWidget(self.model_select,1)
        left.addLayout(model_row)
        self.model_hint=self.label('模型文件：hand_landmarker.task = 手指弯曲/手指数/手腕位置（最快，演出用）；gesture_recognizer.task = 多给握拳、张开等标签；holistic_landmarker.task = 脸+双手+姿态（当前 mediapipe 0.10.32 不支持）。',
                                   'font-size:11px;color:#7C8698;')
        left.addWidget(self.model_hint)
        self.camera_select.currentIndexChanged.connect(lambda _:self.perform(self.restart_camera))
        self.camera_mode.currentIndexChanged.connect(lambda _:self.perform(self.restart_camera))
        self.model_select.currentIndexChanged.connect(self.on_model_change)
        self.vision=self.label('SHOW YOUR HAND','font-size:19px;color:#C9D4E3;'); left.addWidget(self.vision)
        self.progress=QtWidgets.QProgressBar(); self.progress.setRange(0,100); self.progress.hide(); left.addWidget(self.progress)
        self.mech=QtWidgets.QWidget(); mlay=QtWidgets.QVBoxLayout(self.mech); mlay.setContentsMargins(0,0,0,0)
        left.addWidget(self.mech)
        row=QtWidgets.QHBoxLayout(); mlay.addLayout(row)
        self.rebind=self.button('REBIND',lambda:self.motion.bind(False)); row.addWidget(self.rebind)
        self.closed=self.button('RECORD FIST',self.record_closed); row.addWidget(self.closed)
        self.cancel=self.button('CANCEL',self.cancel_binding); self.cancel.hide(); row.addWidget(self.cancel)
        heading=QtWidgets.QHBoxLayout();mlay.addLayout(heading)
        heading.addWidget(self.label('FINGER ANGLES · LIVE'));heading.addStretch()
        heading.addWidget(self.label('TARGET','font-size:12px;color:#8B95A7;'))
        self.bars=[];self.output_labels=[]
        for name,pin in zip(['INDEX','MIDDLE','RING','PINKY'],[25,26,27,14]):
            row=QtWidgets.QHBoxLayout(); mlay.addLayout(row); row.addWidget(self.label(f'{name} · GPIO{pin}'))
            bar=QtWidgets.QProgressBar(); bar.setRange(0,135); bar.setFormat('%v°'); self.bars.append(bar); row.addWidget(bar,1)
            target=self.label('—','font-size:12px;color:#8B95A7;');target.setMinimumWidth(78);self.output_labels.append(target);row.addWidget(target)
        mlay.addWidget(self.label('Live angles; targets only when connected. Thumb unused.','font-size:12px;color:#8B95A7;'))
        self.mech.setVisible(False)
        rightw=QtWidgets.QWidget(); rightw.setMinimumWidth(520); rightw.setMaximumWidth(700)
        right=QtWidgets.QVBoxLayout(rightw); right.setSpacing(3); right.setContentsMargins(0,0,0,0)
        root.addWidget(rightw,2)
        # 顶部醒目的可视化入口
        self.visual_top=self.button('◉  VJ 视觉演出  ·  F',self.show_visual,True)
        self.visual_top.setMinimumHeight(48)
        self.visual_top.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.visual_top.setStyleSheet('background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #B6FF3B,stop:1 #22E6C8);border:2px solid #B6FF3B;border-radius:8px;color:#07070A;font-size:17px;font-weight:900;letter-spacing:2px;padding:12px;')
        self.visual_top.setMinimumHeight(0); self.visual_top.setMaximumHeight(32)
        self.visual_top.setStyleSheet('background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #B6FF3B,stop:1 #22E6C8);border:1px solid #B6FF3B;border-radius:7px;color:#07070A;font-size:13px;font-weight:900;padding:3px 10px;')
        cameras.addWidget(self.visual_top)
        # 可视化入口并入 PLAY MODE 行，节省一整行高度
        box=QtWidgets.QGroupBox('CONNECTION'); right.addWidget(box); controls=QtWidgets.QVBoxLayout(box)
        ports=QtWidgets.QHBoxLayout(); controls.addLayout(ports)
        self.ports=QtWidgets.QComboBox(); ports.addWidget(self.ports,1)
        self.refresh=self.button('REFRESH',self.refresh_ports); ports.addWidget(self.refresh)
        self.port_hint=self.label('','font-size:12px;color:#8B95A7;');controls.addWidget(self.port_hint)
        self.connect_button=self.button('CONNECT ESP32',self.connect_board); controls.addWidget(self.connect_button)
        self.status=self.label('CONNECT ESP32，然后张开手掌绑定'); controls.addWidget(self.status)
        self.speed=self.label('HOST: direct · BOARD: offline','color:#8B95A7;font-size:12px;'); controls.addWidget(self.speed)
        controls.addWidget(self.label('RANGE'))
        self.range=QtWidgets.QComboBox(); self.range.addItems(['0–90° LIMITED','0–135° DEFAULT']); self.range.setCurrentIndex(1);self.range.currentIndexChanged.connect(self.change_limit); controls.addWidget(self.range)
        self.start=self.button('BIND & FOLLOW',self.start_follow,True); controls.addWidget(self.start)
        row=QtWidgets.QHBoxLayout(); controls.addLayout(row)
        self.pause=self.button('PAUSE',self.motion.pause); row.addWidget(self.pause)
        self.zero=self.button('ZERO',lambda:self.link.begin('zero')); row.addWidget(self.zero)
        self.stop=self.button('STOP · SPACE',self.link.stop); self.stop.setStyleSheet('background:#E5484D;border:1px solid #E5484D;color:white;'); controls.addWidget(self.stop)
        shortcut=QtGui.QShortcut(QtGui.QKeySequence('Space'),self); shortcut.activated.connect(lambda:self.perform(self.link.stop))
        # P 全局暂停：VJ 窗口在全屏时也能按
        _p=QtGui.QShortcut(QtGui.QKeySequence('P'),self); _p.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        _p.activated.connect(lambda:self.perform(self.toggle_play))
        shortcut_f=QtGui.QShortcut(QtGui.QKeySequence('F'),self); shortcut_f.activated.connect(self.show_visual)
        controls.addWidget(self.label('Tracks one hand. Holds through occlusion.','font-size:12px;color:#8B95A7;'))
        sound=QtWidgets.QGroupBox('GESTURE SYNTH'); right.insertWidget(0,sound)
        notes=QtWidgets.QVBoxLayout(sound)
        self.dark_on=QtWidgets.QCheckBox('🌑 DARK WAVE · PHRYGIAN · DRONE'); self.dark_on.setChecked(False)
        self.dark_on.toggled.connect(self.toggle_dark); notes.addWidget(self.dark_on)
        row=QtWidgets.QHBoxLayout(); notes.addLayout(row); row.addWidget(self.label('SCENE'))
        self.scene_box=QtWidgets.QComboBox(); self.scene_box.addItem('AUTO ROTATE 75s',-1)
        for index,name in enumerate(SCENE_NAMES): self.scene_box.addItem(name,index)
        self.scene_box.currentIndexChanged.connect(self.change_scene); row.addWidget(self.scene_box,1)
        row=QtWidgets.QHBoxLayout(); notes.addLayout(row); row.addWidget(self.label('VOLUME'))
        self.volume=QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.volume.setRange(0,100); self.volume.setValue(70)
        self.volume.valueChanged.connect(self.change_volume); row.addWidget(self.volume,1)
        # 节奏鼓机
        drow=QtWidgets.QHBoxLayout(); notes.addLayout(drow)
        self.drum_on=QtWidgets.QCheckBox('808 DRUM MACHINE'); self.drum_on.setChecked(False)
        self.drum_on.toggled.connect(self.toggle_drums); drow.addWidget(self.drum_on)
        drow.addWidget(self.label('BPM'))
        self.bpm_box=QtWidgets.QSpinBox(); self.bpm_box.setRange(60,180); self.bpm_box.setValue(120)
        self.bpm_box.valueChanged.connect(self.change_bpm); drow.addWidget(self.bpm_box)
        self.sound_status=self.label('PLAYING · BEND FINGERS FOR MELODY','font-size:12px;color:#8B95A7;')
        notes.addWidget(self.sound_status)
        music_box=QtWidgets.QGroupBox('AUDIO · REMIX ENGINE'); right.insertWidget(2,music_box)
        self.music_box=music_box
        mu=QtWidgets.QVBoxLayout(music_box); mu.setContentsMargins(10,12,10,2); mu.setSpacing(2)
        # PLAY TRACK：实时显示「手势 → 音效」，避免看不见当前用哪个引擎
        self.g_gesture=self.label('GESTURE · 举起手','font-size:13px;font-weight:700;color:#B6FF3B;letter-spacing:1px;')
        mu.addWidget(self.g_gesture)
        # ---- 两种模式互斥：播放音轨，或把手势作为 MIDI 乐器送入 Ableton ----
        mode_box=QtWidgets.QGroupBox('PLAY MODE'); right.insertWidget(0,mode_box)
        mode_layout=QtWidgets.QVBoxLayout(mode_box); mode_layout.setContentsMargins(10,10,10,6); mode_layout.setSpacing(4)
        mb=QtWidgets.QHBoxLayout(); mode_layout.addLayout(mb); mb.setSpacing(18)
        self.mode_group=QtWidgets.QButtonGroup(self); self.mode_group.setExclusive(True)
        self.free_on=QtWidgets.QCheckBox('FREE PLAY (OLD)')
        self.music_on=QtWidgets.QCheckBox('PLAY TRACK')
        self.live_on=QtWidgets.QCheckBox('FREE PLAY')
        for w in (self.live_on,self.music_on):
            w.setChecked(False); self.mode_group.addButton(w); mb.addWidget(w)
        self.free_on.setChecked(False); self.free_on.setVisible(False)   # 旧 FREE PLAY 已合并进 LIVE
        self.free_on.toggled.connect(self.toggle_free)
        mb.addStretch()
        self.music_on.toggled.connect(self.toggle_music)
        self.live_on.toggled.connect(self.toggle_live)
        self.live_config=QtWidgets.QWidget(); lc=QtWidgets.QVBoxLayout(self.live_config)
        lc.setContentsMargins(0,4,0,2); lc.setSpacing(3)
        port_row=QtWidgets.QHBoxLayout(); lc.addLayout(port_row)
        port_row.addWidget(self.label('MIDI PORT'))
        self.midi_port=QtWidgets.QComboBox(); port_row.addWidget(self.midi_port,1)
        port_row.addWidget(self.button('↻ REFRESH',self.refresh_midi_ports))
        port_row.addWidget(self.label('CH'))
        self.midi_ch=QtWidgets.QSpinBox(); self.midi_ch.setRange(1,16); self.midi_ch.setValue(1); self.midi_ch.setFixedWidth(54)
        port_row.addWidget(self.midi_ch)
        self.midi_status=self.label('先启动 loopMIDI 并创建虚拟端口，再点刷新。','font-size:11px;color:#8B95A7;')
        lc.addWidget(self.midi_status)
        audio_row=QtWidgets.QHBoxLayout(); lc.addLayout(audio_row)
        audio_row.addWidget(self.label('AUDIO OUT'))
        self.audio_out=QtWidgets.QComboBox(); audio_row.addWidget(self.audio_out,1)
        self.refresh_audio_outputs()
        self.audio_out.currentIndexChanged.connect(self._audio_out_changed)
        # 录制/伴奏这一整块放进独立容器，PLAY TRACK 时整块隐藏
        self.rec_box=QtWidgets.QWidget()
        _rl=QtWidgets.QVBoxLayout(self.rec_box); _rl.setContentsMargins(0,0,0,0); _rl.setSpacing(6)
        rec_row=QtWidgets.QHBoxLayout(); _rl.addLayout(rec_row)
        mode_layout.addWidget(self.rec_box)
        self.recorder=Recorder()
        self.btn_rec=self.button('● 录制手势 MIDI',self.toggle_rec)
        self.btn_rec_save=self.button('导出 .mid',self.export_midi)
        self.btn_acc=self.button('▶ 播放伴奏',self.toggle_accomp)
        rec_row.addWidget(self.btn_acc); rec_row.addWidget(self.btn_rec); rec_row.addWidget(self.btn_rec_save)
        self.btn_jazz=self.button('JAZZ 即兴',self.toggle_jazz)
        self.btn_jazz.setToolTip('默认只能弹和弦内音；打开后可弹调内张力音（9/11/13）')
        rec_row.addWidget(self.btn_jazz)
        self.btn_fingers=self.button('五指和弦',self.toggle_fingers)
        self.btn_fingers.setToolTip('默认关闭：只有手腕主音。打开后每根伸直的手指各弹一个和弦音（最多 5 个音同时响）')
        rec_row.addWidget(self.btn_fingers)
        self.rec_status=self.label('录完点「导出 .mid」，拖进 Ableton 的 MIDI 轨即可','font-size:11px;color:#8B95A7;')
        _rl.addWidget(self.rec_status)
        self.chord_label=self.label('当前和弦  —','font-size:16px;font-weight:800;color:#B6FF3B;letter-spacing:1.5px;')
        _rl.addWidget(self.chord_label)
        mode_layout.addWidget(self.live_config)
        self.live_config.setVisible(False)
        self.refresh_midi_ports()
        self.midi_port.currentIndexChanged.connect(self._midi_port_changed)
        self.midi_ch.valueChanged.connect(self._midi_channel_changed)
        self.track_rows=QtWidgets.QWidget(); tv=QtWidgets.QVBoxLayout(self.track_rows); tv.setContentsMargins(0,0,0,0); tv.setSpacing(4)
        mu.addWidget(self.track_rows)
        mrow=QtWidgets.QHBoxLayout(); tv.addLayout(mrow)
        self.music_file=QtWidgets.QComboBox(); self.refresh_music(); mrow.addWidget(self.music_file,1)
        self.music_file.currentIndexChanged.connect(lambda _:self.change_music(self.music_file.currentData()))
        mrow.addWidget(self.button('IMPORT',self.import_music,True))
        mrow.addWidget(self.button('REFRESH',self.refresh_music))
        mrow.addWidget(self.button('FOLDER',self.open_music_folder))
        mrow2=QtWidgets.QHBoxLayout(); tv.addLayout(mrow2); mrow2.addWidget(self.label('TRACK VOLUME'))
        self.music_vol=QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.music_vol.setRange(0,100); self.music_vol.setValue(42)
        self.music_vol.valueChanged.connect(self.change_music_vol); mrow2.addWidget(self.music_vol,1)
        srow=QtWidgets.QHBoxLayout(); mu.addLayout(srow); srow.setSpacing(16)
        c1=QtWidgets.QVBoxLayout(); c1.setSpacing(2); srow.addLayout(c1,1)
        c1.addWidget(self.label('REVERB','font-size:10px;color:#8B95A7;letter-spacing:1px;'))
        self.rev_slider=QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.rev_slider.setRange(0,100); self.rev_slider.setValue(25)
        self.rev_slider.valueChanged.connect(lambda v: setattr(self.synth,'reverb_wet',v/100.0))
        c1.addWidget(self.rev_slider)
        c2=QtWidgets.QVBoxLayout(); c2.setSpacing(2); srow.addLayout(c2,1)
        c2.addWidget(self.label('DELAY','font-size:10px;color:#8B95A7;letter-spacing:1px;'))
        self.dly_slider=QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.dly_slider.setRange(0,100); self.dly_slider.setValue(0)
        self.dly_slider.valueChanged.connect(lambda v: setattr(self.synth,'delay_wet',v/100.0*0.6))
        c2.addWidget(self.dly_slider)
        c3=QtWidgets.QVBoxLayout(); c3.setSpacing(2); srow.addLayout(c3,1)
        c3.addWidget(self.label('DRAMA','font-size:10px;color:#8B95A7;letter-spacing:1px;'))
        self.drama_slider=QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.drama_slider.setRange(0,150); self.drama_slider.setValue(100)
        self.drama_slider.valueChanged.connect(lambda v: setattr(self.synth,'drama',v/100.0))
        c3.addWidget(self.drama_slider)
        prow3=QtWidgets.QHBoxLayout(); mu.addLayout(prow3)
        self.mode_stack=QtWidgets.QStackedWidget()
        p0=QtWidgets.QWidget(); h0=QtWidgets.QHBoxLayout(p0); h0.setContentsMargins(0,0,0,0); h0.setSpacing(5)
        _fx_tip={'WARM':'温暖：低混响、短延迟，声音靠前顺滑','BRIGHT':'明亮：少混响、高频多，通透清晰',
                 'WIDE':'宽阔：大混响 + 长延迟，空间铺开','PUNCH':'有力：几乎无空间，动态硬朗',
                 'DEEP':'厚重：低频铺底，低频更沉'}
        for _n in ('WARM','BRIGHT','WIDE','PUNCH','DEEP'):
            _b=self.button(_n,(lambda n=_n: self.apply_fx_preset(n))); _b.setToolTip(_fx_tip[_n]); h0.addWidget(_b)
        p1=QtWidgets.QWidget(); h2=QtWidgets.QHBoxLayout(p1); h2.setContentsMargins(0,0,0,0); h2.setSpacing(4)
        _st_tip={-1:'自动：层数交给手势（1~5 指）决定',1:'贝斯层：底鼓 + 贝斯，最稳的骨架',
                 2:'打击层：底鼓 + 打击，节奏更密',3:'律动层：底鼓 + 打击 + 贝斯',
                 4:'旋律层：底鼓 + 打击 + 乌德琴',5:'全轨：五层同时开，最满'}
        for _n,_g in (('AUTO',-1),('BASS',1),('PERC',2),('GROOVE',3),('OUD',4),('FULL',5)):
            _b=self.button(_n,(lambda g=_g: self.pick_emotion_style(g))); _b.setToolTip(_st_tip[_g]); h2.addWidget(_b)
        for _p in (p0,p1): self.mode_stack.addWidget(_p)
        prow3.addWidget(self.mode_stack)
        self.mode_desc=self.label('FX PRESET → 只改音色空间感（混响 / 延迟 / 力度），不改动乐曲本身','font-size:11px;color:#8B95A7;letter-spacing:.3px;')
        mu.addWidget(self.mode_desc)
        self.finger_hint=self.label('FINGERS → <span style="color:#6EC1FF">1 WARM</span> · <span style="color:#FF8A3B">2 BRIGHT</span> · <span style="color:#B6FF3B">3 WIDE</span> · <span style="color:#FFD84D">4 PUNCH</span> · <span style="color:#C9A7FF">5 DEEP</span>（叠加在原曲上）','font-size:10px;color:#8B95A7;letter-spacing:.2px;')
        mu.addWidget(self.finger_hint)
        mu.addWidget(self.label('GESTURE → 手腕左右选和弦内音 · 上下换八度 · 手指 = 和弦各音（TAPE/RISER/GATE 等音效不再跟手势）','font-size:10px;color:#8B95A7;letter-spacing:.3px;'))
        lbox=QtWidgets.QGroupBox('NOW PLAYING'); right.insertWidget(3,lbox)
        self.now_box=lbox
        lv=QtWidgets.QVBoxLayout(lbox); lv.setContentsMargins(10,8,10,2); lv.setSpacing(1)
        _row=QtWidgets.QHBoxLayout(); _row.setSpacing(18)
        _cl=QtWidgets.QVBoxLayout(); _cl.setSpacing(0)
        _cl.addWidget(self.label('CHORD · 当前和弦','font-size:11px;color:#7C8698;letter-spacing:1px;'))
        self.chord_big=self.label('—','font-size:34px;font-weight:900;color:#22E6C8;letter-spacing:2px;')
        self.chord_big.setFixedHeight(44); _cl.addWidget(self.chord_big)
        _row.addLayout(_cl)
        _nl=QtWidgets.QVBoxLayout(); _nl.setSpacing(0)
        _nl.addWidget(self.label('NOTE · 当前音','font-size:11px;color:#7C8698;letter-spacing:1px;'))
        self.fx_big=self.label('','font-size:34px;font-weight:900;color:#B6FF3B;letter-spacing:2px;')
        self.fx_big.setFixedHeight(44); _nl.addWidget(self.fx_big)
        _row.addLayout(_nl); _row.addStretch()
        lv.addLayout(_row)
        self.coach_now=self.label('NOW · NO FX','font-size:13px;font-weight:700;color:#8B95A7;')
        self.coach_now.setFixedHeight(26); lv.addWidget(self.coach_now)
        self.coach_tip=self.label('SHOW YOUR HAND TO START','font-size:12px;color:#8B95A7;')
        lv.addWidget(self.coach_tip)
        self.transport_rows=QtWidgets.QWidget(); trv=QtWidgets.QVBoxLayout(self.transport_rows); trv.setContentsMargins(0,0,0,0); trv.setSpacing(4)
        mu.addWidget(self.transport_rows)
        prow=QtWidgets.QHBoxLayout(); trv.addLayout(prow)
        self.music_bar=QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.music_bar.setRange(0,1000); self.music_bar.setValue(0)
        self.music_bar.sliderPressed.connect(lambda:self.set_seeking(True))
        self.music_bar.sliderReleased.connect(self.seek_music)
        prow.addWidget(self.music_bar,1)
        self.music_time=self.label('00:00 / 00:00','font-size:12px;color:#8B95A7;'); self.music_time.setMinimumWidth(100)
        prow.addWidget(self.music_time)
        self._seeking=False
        pbtn=QtWidgets.QHBoxLayout(); trv.addLayout(pbtn); pbtn.setSpacing(6)
        _bs='padding:8px 6px;font-size:12px;'
        self.play_btn=self.button('⏸ PAUSE',self.toggle_play,True)
        self.play_btn.setStyleSheet(_bs+'background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #B6FF3B,stop:1 #22E6C8);border:1px solid #B6FF3B;color:#07070A;font-weight:800;')
        pbtn.addWidget(self.play_btn,1)
        for _t,_fn in (('RESTART',self.rewind_music),('CLEAR',self.clear_fx)):
            _b=self.button(_t,_fn); _b.setStyleSheet(_bs); pbtn.addWidget(_b,1)
        self.music_status=self.label('','font-size:13px;color:#8B95A7;'); self.music_status.setFixedHeight(18)
        mu.addWidget(self.music_status)
        self.transport_rows.setVisible(True)
        # 记住上次选的曲子；没有就用内置 DEMO 做背景，避免界面一片死寂
        st=QtCore.QSettings('HandFollow','Sound')
        last=str(st.value('music/file','') or '')
        self.music_vol.setValue(int(st.value('music/vol',42) or 42))
        builtin=('Flecks in Silence.mp3','Fragmented Motif.mp3','Gradually Widening.mp3','Pulse and Pattern.mp3')
        # 上次选的是自己导入的曲子就沿用它；否则统一用内置 DEMO，避免每次都放同一首实验曲
        idx=self.music_file.findData(last) if (last and last not in builtin) else -1
        if idx<0: idx=self.music_file.findData('Fragmented Motif.mp3')
        if idx<0 and self.music_file.count()>1: idx=1
        if idx>=0:
            # 只记住上次选的曲子，不自动勾选 PLAY TRACK、不自动播放
            self.music_file.blockSignals(True)
            self.music_file.setCurrentIndex(idx)
            self.music_file.blockSignals(False)
            self._music_msg('TRACK READY · 点 ▶ PLAY 或勾选 PLAY TRACK 开始播放')
            # 启动默认是 PLAY TRACK 模式：禁用演奏层，避免手一抬就叠音
            self.synth.perf_enabled=False; self._sync_perf_buttons()

        calibration=QtWidgets.QGroupBox('已保存的四指零位'); right.addWidget(calibration)
        layout=QtWidgets.QVBoxLayout(calibration)
        self.confirmed=QtWidgets.QCheckBox('使用这只机械手已核对的零位和方向'); self.confirmed.setChecked(True); layout.addWidget(self.confirmed)
        layout.addWidget(self.label('MG90S · 完全伸直 2417 µs\n0° 伸直，顺时针 135° 全缩；可选 90° 限幅。','font-size:12px;color:#8B95A7;'))
        layout.addWidget(self.button('端点设置…',self.edit_settings))
        self.update_button=self.button('更新 ESP32 到最快版本…',self.update_firmware); layout.addWidget(self.update_button)
        self.support_w=QtWidgets.QWidget(); slay=QtWidgets.QHBoxLayout(self.support_w); slay.setContentsMargins(0,0,0,0)
        right.addWidget(self.support_w)
        slay.addWidget(self.button('摄像头权限',self.camera_permissions))
        slay.addWidget(self.button('复制诊断信息',self.copy_diagnostics))
        # 精简模式：机械手 / MIDI / 本地合成器默认收起
        self.adv_widgets=[sound,box,calibration,self.support_w,self.mech]
        for w in self.adv_widgets: w.setVisible(False)
        self.adv_btn=self.button('⚙ ADVANCED',self.toggle_advanced)
        right.addWidget(self.adv_btn)
        right.addStretch()
        right.addWidget(self.label(f'本机识别 · 无需联网 · 不录制或上传画面\nWindows 64 位 · 版本 {VERSION}','font-size:12px;color:#8B95A7;'))
    def toggle_advanced(self):
        show=not self.adv_widgets[0].isVisible()
        for w in self.adv_widgets: w.setVisible(show)
        self.adv_btn.setText('⚙ HIDE ADVANCED' if show else '⚙ ADVANCED')
    def perform(self, fn):
        try: fn()
        except Exception as exc:
            self.log(traceback.format_exc()); QtWidgets.QMessageBox.warning(self,'提示',str(exc))
    def refresh_ports(self):
        from serial.tools.list_ports import comports
        self.last_ports=time.monotonic()
        devices=sorted(comports(),key=lambda p:(p.vid is None,p.device))
        self.port_devices=[dict(port=p.device,name=p.description,vid=p.vid,pid=p.pid) for p in devices]
        previous=self.ports.currentData(); self.ports.clear()
        for p in devices:self.ports.addItem(f'{p.device} · {p.description}',p.device)
        if not devices:self.ports.addItem('未发现 COM 串口',None)
        i=self.ports.findData(previous)
        if i>=0:self.ports.setCurrentIndex(i)
        self.port_hint.setText('未发现 ESP32 串口：插好 USB 数据线后会自动刷新；仍无串口请检查 USB 串口驱动。' if not devices else '')
        self.port_hint.setVisible(not devices)
    def launch_camera(self):
        self.last_frame=-1;self.last_preview=-1;self.rgb=None;self.motion.miss();self.synth.release()
        self.restarting_at=None
        self.camera=Camera(ROOT/'models'/self.model_settings['model'],**self.camera_settings,log=self.log)
        self.camera.start()
    def on_model_change(self):
        """切换识别模型；不支持的类型给出提示并回退，避免识别直接失败。"""
        name=self.model_select.currentData()
        if not name:return
        if 'holistic' in name:
            try:
                import mediapipe as mp
                ok=hasattr(mp.tasks.vision,'HolisticLandmarker')
            except Exception:
                ok=False
            if not ok:
                QtWidgets.QMessageBox.information(self,'这个模型当前不可用',
                    'holistic_landmarker.task 需要更高版本的 mediapipe（当前 0.10.32 没有 HolisticLandmarker）。\n\n'
                    '继续用 hand_landmarker.task 即可，功能和手指识别完全够演出。')
                self.model_select.blockSignals(True)
                self.model_select.setCurrentIndex(max(0,self.model_select.findData(self.model_settings['model'])))
                self.model_select.blockSignals(False)
                return
        self.perform(self.restart_camera)
    def restart_camera(self):
        if self.restarting_at is not None:return
        self.camera_settings={'index':self.camera_select.currentData(),'backend':self.camera_mode.currentData()}
        self.camera_settings_file.write_text(json.dumps(self.camera_settings),encoding='utf-8')
        model=self.model_select.currentData() or 'hand_landmarker.task'
        if model!=self.model_settings.get('model'):
            self.model_settings={'model':model}
            self.model_settings_file.write_text(json.dumps(self.model_settings),encoding='utf-8')
            self.log(f'MODEL SWITCH {model}')
        self.motion.miss();self.synth.release();self.preview.clear();self.preview.setText('正在切换摄像头…')
        if self.camera:
            self.camera.close();self.restarting_at=time.monotonic()
        elif not self.demo:self.launch_camera()
    def camera_permissions(self):
        if sys.platform=='win32':QtGui.QDesktopServices.openUrl(QtCore.QUrl('ms-settings:privacy-webcam'))
        else:QtWidgets.QMessageBox.information(self,'摄像头权限','请在 Windows 设置中允许桌面应用访问摄像头。')
    def copy_diagnostics(self):
        from importlib.metadata import version,PackageNotFoundError
        versions={}
        for name in ['opencv-contrib-python','mediapipe','PySide6_Essentials','numpy','pyserial']:
            try:versions[name]=version(name)
            except PackageNotFoundError:versions[name]='未安装'
        report={'app':VERSION,'platform':sys.platform,'python':sys.version.split()[0],
                'packages':versions,'camera':self.camera.diagnostics() if self.camera else None,
                'serial_ports':self.port_devices,'board_connected':self.link.connected,'board_fast':self.link.fast}
        QtWidgets.QApplication.clipboard().setText(json.dumps(report,ensure_ascii=False,indent=2))
        QtWidgets.QMessageBox.information(self,'已复制','诊断信息已复制，可直接粘贴给协助排查的人。不包含摄像头画面。')
    def connect_board(self):
        if self.link.serial:self.link.disconnect();return
        port=self.ports.currentData()
        if not port: raise ValueError('未找到串口，请CONNECT ESP32 后刷新')
        self.link.connect(port)
    def start_follow(self):
        if not self.confirmed.isChecked(): raise ValueError('请先核对零位和方向')
        if not self.motion.bound:self.motion.bind(True)
        else:self.link.begin()
    def change_limit(self, i): self.motion.limit=90 if i==0 else 135
    def _mode_off(self,keep):
        """切换播放方式时，关闭不相干的本地声源和 MIDI 输出。"""
        s=self.synth
        s.perf_enabled = keep not in ('track','live')
        if keep in ('track','live'): s.stop_perf()
        if keep in ('track','live') and hasattr(self,'drum_on') and self.drum_on.isChecked():
            self.drum_on.blockSignals(True); self.drum_on.setChecked(False); self.drum_on.blockSignals(False)
        if keep!='track':
            s.music_on=False; self.clear_live_fx()
        s.enabled=False; s.drums_enabled=False
        if keep!='emotion': s.emotion_on=False
        if keep!='live':
            self.midi.close(); s.midi_drums=None
            if hasattr(self,'live_on') and self.live_on.isChecked():
                self.live_on.blockSignals(True); self.live_on.setChecked(False); self.live_on.blockSignals(False)
        if hasattr(self,'mode_stack'):
            self.mode_stack.setCurrentIndex({'track':0,'emotion':1}.get(keep,0))
        if hasattr(self,'mode_desc'):
            _d={'track':'FX PRESET → 只改音色空间感（混响 / 延迟 / 力度），不改动乐曲本身',
                'emotion':'STYLE → 换掉鼓组 / 速度 / 和弦，等于换一首曲子',
                'live':'HAND → MIDI notes + CC11 expression / CC10 pan → Ableton；本地自由声关闭'}
            self.mode_desc.setText(_d.get(keep,''))
        if hasattr(self,'finger_hint'):
            self.finger_hint.setVisible(True)
            if keep=='live':
                self.finger_hint.setText('HAND → 手指触发音符 · 手腕高度选音高 · 张合控制 CC11 · 左右控制 CC10')
            elif keep=='emotion':
                self.finger_hint.setText('FINGERS → <span style="color:#6EC1FF">1 BASS</span> · <span style="color:#FF6E4D">2 PERC</span> · <span style="color:#B6FF3B">3 GROOVE</span> · <span style="color:#FFD84D">4 OUD</span> · <span style="color:#C9A7FF">5 FULL</span>（一层层叠上去）')
            else:
                self.finger_hint.setText('FINGERS → <span style="color:#6EC1FF">1 WARM</span> · <span style="color:#FF8A3B">2 BRIGHT</span> · <span style="color:#B6FF3B">3 WIDE</span> · <span style="color:#FFD84D">4 PUNCH</span> · <span style="color:#C9A7FF">5 DEEP</span>（叠加在原曲上）')
        if hasattr(self,'track_rows'):
            self._genre_raw_applied=-1
            self.track_rows.setVisible(keep=='track')
            self.transport_rows.setVisible(keep=='track')
        if hasattr(self,'live_config'):
            self.live_config.setVisible(keep=='live')
    def fx_armed(self):
        """DJ 表演手势（搓碟/切片/甩尾）只在 PLAY TRACK 模式下生效。"""
        return self.music_on.isChecked()
    def toggle_dark(self,on):
        self.midi.set_dark(on)
        if on:
            self.bpm_box.blockSignals(True); self.bpm_box.setValue(100); self.bpm_box.blockSignals(False)
            self.synth.bpm=100.0
            if '暗潮 DarkWave' in SCENE_NAMES:
                idx=SCENE_NAMES.index('暗潮 DarkWave')
                self.scene_box.blockSignals(True); self.scene_box.setCurrentIndex(idx+1); self.scene_box.blockSignals(False)
                self.synth.set_scene(idx)
            self.sound_status.setText('Dark Wave：弗里几亚音阶 · 幽灵 drone 已开启')
        else:
            self.bpm_box.blockSignals(True); self.bpm_box.setValue(120); self.bpm_box.blockSignals(False)
            self.synth.bpm=120.0
            self.sound_status.setText('PLAYING · BEND FINGERS FOR MELODY')
    def change_scene(self,i): self.synth.set_scene(self.scene_box.currentData())
    def change_volume(self,v): self.synth.gain=v/100
    def toggle_drums(self,on): self.synth.drums_enabled=bool(on)
    def refresh_music(self):
        name=self.music_file.currentData() if hasattr(self,'music_file') else ''
        self.music_file.blockSignals(True); self.music_file.clear()
        files=self.synth.list_music()
        self.music_file.addItem('— 选择音轨 —','')
        for f in files: self.music_file.addItem(f,f)
        if name in files: self.music_file.setCurrentIndex(self.music_file.findData(name))
        else: self.music_file.setCurrentIndex(0)
        self.music_file.blockSignals(False)
        if hasattr(self, 'music_status') and not files:
            self._music_msg('目录为空：点「IMPORT AUDIO…」加载你自己的曲子')
    def open_music_folder(self):
        try:
            os.startfile(str(TRACK_DIR))
        except Exception as exc:
            self._music_msg(f'打开失败：{exc}')
    def import_music(self):
        path,_=QtWidgets.QFileDialog.getOpenFileName(self,'选择要加载的音频',str(TRACK_DIR),
                                                     '音频文件 (*.wav *.mp3 *.flac *.m4a *.ogg *.aif *.aiff);;所有文件 (*.*)')
        if not path: return
        ok,msg=self.synth.load_music(path)
        if not ok:
            self._music_msg(msg); return
        # 导入即切到 TRACK 模式（互斥组会自动取消另外两个勾选）
        for w in (self.live_on,self.drum_on):
            if w.isChecked():
                w.blockSignals(True); w.setChecked(False); w.blockSignals(False)
        self.synth.enabled=False; self.synth.drums_enabled=False; self.synth.emotion_on=False
        self.synth.music_on=True
        self.synth.perf_enabled=False; self.synth.stop_perf()
        self.music_on.blockSignals(True); self.music_on.setChecked(True); self.music_on.blockSignals(False)
        if hasattr(self,'play_btn'): self.play_btn.setText('⏸ PAUSE')
        self._music_msg('正在播放：'+msg)
        self._sync_perf_buttons()
    def change_music(self,name):
        if not name: return
        QtCore.QSettings('HandFollow','Sound').setValue('music/file',name)
        ok,msg=self.synth.load_music(name)
        self._music_msg(('TRACK READY · '+msg) if ok else msg)
        if ok and self.music_on.isChecked(): self.synth.music_on=True
    def _music_msg(self,msg):
        if hasattr(self,'music_status'): self.music_status.setText(msg)
    def clear_live_fx(self):
        """离开 TRACK 模式或手动清除时，把 DJ 表演状态复位。"""
        if self.synth.stutter_on: self.synth.toggle_stutter()
        self.synth.set_drop(False); self.synth.delay_throw=0.0
        self.synth.scratch_rate=0.0; self.synth._scratch_until=0.0
    def set_seeking(self,on):
        self._seeking=bool(on)
    def toggle_play(self):
        if not self.music_on.isChecked():
            if self.synth.music is not None:
                # 已加载过：直接续播，不重新加载，进度不丢
                self.music_on.blockSignals(True); self.music_on.setChecked(True); self.music_on.blockSignals(False)
                self.synth.music_on=True
                self.play_btn.setText('⏸ PAUSE')
                return
            self.music_on.setChecked(True)
            self.play_btn.setText('⏸ PAUSE')
            return
        self.synth.music_on = not self.synth.music_on
        self.play_btn.setText('⏸ PAUSE' if self.synth.music_on else '▶ PLAY')
    def rewind_music(self):
        self.synth.seek_music(0.0)
    def gesture_label(self):
        """把四指弯曲状态翻译成可读手势名：握拳 / 1~4 指 / 张开。"""
        lv=getattr(self,'_curls',None) or self.synth.snapshot()
        names=('IDX','MID','RING','PNK')
        ext=[i for i,v in enumerate(lv) if v<0.40]
        if not ext: return 'FIST · 握拳'
        if len(ext)==4: return 'OPEN · 张开'
        return f'{len(ext)} FINGER · '+'/'.join(names[i] for i in ext)
    def roll_bed(self):
        """FREE PLAY 垫底素材：从素材库随机换一首。"""
        items=[self.music_file.itemData(i) for i in range(self.music_file.count())]
        items=[i for i in items if i]
        if not items: return
        import random
        nm=random.choice(items)
        ok,_=self.synth.load_music(nm)
        if ok:
            self.synth._slices=None; self.synth._voices=[]
            self.synth._last_step=-1
            self._flash_fx(os.path.splitext(os.path.basename(nm))[0][:16],'素材垫底循环','#B6FF3B',1.4)
    def apply_fx_preset(self,name):
        """PLAY TRACK 专用：给导入的音频换一套音效性格。"""
        pr={'WARM':(52,14,88),'BRIGHT':(22,18,112),'WIDE':(70,55,100),'PUNCH':(14,6,124),'DEEP':(34,30,96)}.get(name)
        if not pr: return
        self.rev_slider.setValue(pr[0]); self.dly_slider.setValue(pr[1]); self.drama_slider.setValue(pr[2])
        tip={'WARM':'温暖顺滑','BRIGHT':'明亮通透','WIDE':'宽阔空间','PUNCH':'紧实有力','DEEP':'厚重低频'}[name]
        self._flash_fx(name,'音效预设 · '+tip,'#6EC1FF',1.6)
    def pick_emotion_style(self,g):
        """EMOTION 专用：手动锁定音乐风格；AUTO 交回手势控制。"""
        if g<0:
            self.style_lock=False; self.synth.genre=0
            self._flash_fx('AUTO','手势控制音乐风格','#B6FF3B',1.6); return
        self.style_lock=True; self.synth.genre=g
        nm={'1':('BASS','#6EC1FF'),'2':('PERC','#FF6E4D'),'3':('GROOVE','#B6FF3B'),
            '4':('OUD','#FFD84D'),'5':('FULL','#C9A7FF')}.get(str(g),('LAYER','#B6FF3B'))
        self._flash_fx(nm[0],'FREE PLAY 分轨层（已锁定）',nm[1],1.6)
    def _sync_mode_panels(self):
        """FREE PLAY 显示手势面板；PLAY TRACK 显示音轨音效面板。"""
        free=not self.music_on.isChecked()
        if hasattr(self,'now_box'): self.now_box.setVisible(free)
        if hasattr(self,'rec_box'): self.rec_box.setVisible(free)   # 伴奏/录制/导出/JAZZ 只在 FREE PLAY 出现
        if hasattr(self,'music_box'): self.music_box.setVisible(not free)
        if hasattr(self,'visual'): self.visual.set_keys_visible(free)   # PLAY TRACK 下 VJ 不显示音阶条
    def toggle_free(self,on):
        self._sync_mode_panels()
        if on:
            # FREE PLAY：停掉所有音频播放，只保留手势写 MIDI
            self.synth.music_on=False
            self.synth.emotion_on=False
            self.synth.drums_enabled=False
            self.synth.enabled=False
            self.synth.stop_perf()
            if hasattr(self,'play_btn'): self.play_btn.setText('▶ PLAY')
            self._music_msg('FREE PLAY · 手势只写 MIDI，不播放音轨')
            self._sync_perf_buttons()
    def _sync_perf_buttons(self):
        """PLAY TRACK 模式下禁用演奏层，避免在原曲上乱加音。"""
        free=self.synth.perf_enabled
        for b in (getattr(self,'solo_btn',None),getattr(self,'stab_btn',None),getattr(self,'fill_btn',None)):
            if b is not None: b.setEnabled(free)
    def trigger_perf(self,kind):
        """加法表演：SOLO / 和弦重击 / 鼓 fill，只在自由模式（SYNTH / EMOTION）叠加。"""
        if not self.synth.perf_enabled:
            self._music_msg('PLAY TRACK 模式不叠加演奏音；切到 SYNTH 或 EMOTION 自由模式再触发')
            return
        if kind=='solo':
            self.synth.trigger_solo(1.0); self._flash_fx('SOLO','叠加一段即兴演奏','#FFD84D',1.6)
        elif kind=='stab':
            self.synth.trigger_stab(1.0); self._flash_fx('CHORD STAB','和弦重击','#FF8AD9',1.2)
        else:
            self.synth.trigger_fill(1.0); self._flash_fx('DRUM FILL','军鼓滚奏加花','#6EC1FF',1.2)
        self._last_perf_t=time.monotonic()
    def _flash_fx(self,name,desc,color,seconds=1.2):
        self._flash=(name,desc,color,time.monotonic()+seconds)
    def coach_hint(self):
        s=self.synth
        if not getattr(s,'present',False): return 'SHOW YOUR HAND · RAISE / LOWER / BEND FINGERS'
        if getattr(s,'corner',None): return 'CORNER FX ACTIVE · MOVE BACK TO CENTER TO RELEASE'
        mode,_=s.filter_amounts()
        if mode: return 'HAND HEIGHT = INTENSITY OF THE ACTIVE EFFECT'
        return 'SHOW 1-5 FINGERS FOR FX · CLOSE FIST TO VISIT THE CORNERS'
    def clear_fx(self):
        s=self.synth
        s.stutter_on=False; s._st_buf.fill(0.0); s._st_w=0; s._st_r=0; s._st_g=0.0
        s.delay_throw=0.0; s._throw_s=0.0; s.drop=0.0; s._drop_s=0.0
        s.scratch_rate=0.0; s._scratch_until=0.0; s.eq_fist=0.0
        s.stop_perf(); self._flash=None
        self._music_msg('All FX cleared')
    def seek_music(self):
        self.synth.seek_music(self.music_bar.value()/1000.0)
        self._seeking=False
    def update_progress(self):
        pos,total=self.synth.music_progress()
        if not self._seeking:
            self.music_bar.setValue(int(pos/total*1000) if total else 0)
        def mmss(t):
            t=int(t); return f'{t//60:02d}:{t%60:02d}'
        self.music_time.setText(f'{mmss(pos)} / {mmss(total)}')
    def fx_text(self):
        s=self.synth; now=time.monotonic(); parts=[]
        if self.music_on.isChecked():
            if now<s._scratch_until:
                parts.append('BACKSPIN' if s.scratch_rate<-0.3 else f'SCRATCH ×{s.scratch_rate:.1f}')
            if s.delay_throw>0.05: parts.append('DELAY THROW')
            if s.stutter_on: parts.append(f'REPEAT {s._st_n/48000*1000:.0f}ms')
            mode,pct=s.filter_amounts()
            if mode: parts.append(f'AUTO FILTER · {mode} {int(pct*100)}%')
            if abs(s.pan-0.5)>0.12: parts.append(f'PAN {"L" if s.pan<0.5 else "R"} {int(abs(s.pan-0.5)*200)}%')
            if s.reverb_wet>0.02 or s.motion>0.15: parts.append(f'REVERB {int(min(1.0,s.reverb_wet+0.45*s.motion)*100)}%')
            if s.delay_wet>0.02: parts.append(f'DELAY {int(s.delay_wet/0.6*100)}%')
            if getattr(s,'corner',None) and s.corner_amt>0.05:
                parts.append({'tape':'CORNER · TAPE STOP','riser':'CORNER · RISER','bass':'CORNER · BASS KILL','gate':'CORNER · GATE'}[s.corner]+f' {int(s.corner_amt*100)}%')
            if getattr(s,'genre',0) and getattr(s,'_ga',0.0)>0.10:
                _m=TRACK_META if self.music_on.isChecked() else GENRE_META
                parts.append(f'{"FX" if self.music_on.isChecked() else "GENRE"} · {_m[s.genre][0]} {int(s._ga*100)}%')
            if s.eq_fist>0.05: parts.append('EQ KILL')
            parts.insert(0,'GESTURE · '+self.gesture_label())
        return ('STATUS · '+' · '.join(parts)) if parts else 'STATUS · NO FX — SHOW YOUR HAND'
    def action_text(self):
        """把当前动作翻译成大字标签：捏 / 滑 / 圈 / 甩。"""
        s=self.synth
        pin=float(getattr(s,'pinch',0.0)); sl=float(getattr(s,'slide',0.0))
        cir=float(getattr(s,'circle',0.0)); mo=float(getattr(s,'motion',0.0))
        if pin>0.30: _hit=(f'◉ PINCH {int(min(1.0,pin)*100)}%','#FF9F1C')
        elif abs(sl)>0.10:
            _hit=((f'↑ SLIDE UP {int(min(1.0,abs(sl))*100)}%','#6FE7FF') if sl>0
                  else (f'↓ SLIDE DOWN {int(min(1.0,abs(sl))*100)}%','#6FE7FF'))
        elif cir>0.20: _hit=('⟳ CIRCLE','#C9A7FF')
        elif mo>0.20: _hit=(f'↔ SWIPE {int(min(1.0,mo)*100)}%','#B6FF3B')
        else: _hit=None
        if _hit: self._act_hold=(_hit[0],_hit[1],time.monotonic()+1.2)
        _h=getattr(self,'_act_hold',None)
        if _h and time.monotonic()<_h[2]: return (_h[0],_h[1])
        return None
    def primary_fx(self):
        """当前最需要被看到的那一个效果：名字 / 说明 / 颜色。"""
        f=getattr(self,'_flash',None)
        if f and time.monotonic()<f[3]: return f[0],f[1],f[2]
        s=self.synth
        c=getattr(s,'corner',None)
        if c and s.corner_amt>0.05:
            name={'tape':'TAPE STOP','riser':'RISER','bass':'BASS KILL','gate':'GATE'}[c]
            return name, EFFECT_DESC[name], '#6EC1FF'
        if getattr(s,'stutter_on',False): return 'BEAT REPEAT', EFFECT_DESC['BEAT REPEAT'], '#FFB84D'
        if time.monotonic()<getattr(s,'_scratch_until',0.0): return 'SCRATCH', '唱盘搓碟', '#FF7AD9'
        if getattr(s,'eq_fist',0.0)>0.15: return 'EQ KILL', EFFECT_DESC['EQ KILL'], '#FF6E6E'
        g=getattr(s,'genre',0)
        if g and getattr(s,'_ga',0.0)>0.25:
            nm,col=(TRACK_META if self.music_on.isChecked() else GENRE_META)[g]
            return nm, EFFECT_DESC.get(nm,''), col
        mode,pct=s.filter_amounts()
        if mode: return f'AUTO FILTER · {mode} {int(pct*100)}%', '高通/低通扫频', '#8B95A7'
        return '', '', '#B6FF3B'
    def toggle_emotion(self,on):
        if not on: return
        self._mode_off('emotion')
        self.synth.emotion_on=True
        self.synth.val=0.5; self.synth.arousal=0.3
        if not getattr(self.synth,'music',None) or len(self.synth.music)==0: self.roll_bed()
        self.synth._slices=None; self.synth._voices=[]; self.synth._last_step=-1
        if hasattr(self,'play_btn'): self.play_btn.setText('▶ PLAY')
        self._music_msg('EMOTION ON · height = mood, speed = intensity')
        self._sync_perf_buttons()
    def toggle_music(self,on):
        self._sync_mode_panels()
        if not on: return
        name=self.music_file.currentData()
        if not name:
            self.music_on.blockSignals(True); self.music_on.setChecked(False); self.music_on.blockSignals(False)
            self._music_msg('先选一首音轨，或点「IMPORT AUDIO…」加载你自己的曲子'); return
        ok,msg=self.synth.load_music(name)
        if not ok:
            self.music_on.blockSignals(True); self.music_on.setChecked(False); self.music_on.blockSignals(False)
            self._music_msg(msg); return
        # TRACK 模式：自动关掉本地合成器、鼓机与情绪引擎，避免叠加
        self._mode_off('track')
        self.synth.music_on=False   # 选中 PLAY TRACK 只是准备，不自动播放
        self._music_msg('TRACK READY · '+msg+' · 点 ▶ PLAY 开始')
        if hasattr(self,'play_btn'): self.play_btn.setText('▶ PLAY')
        self._sync_perf_buttons()
        QtCore.QSettings('HandFollow','Sound').setValue('music/on','1')
    def change_music_vol(self,v):
        self.synth.music_gain=v/100.0*1.2
        QtCore.QSettings('HandFollow','Sound').setValue('music/vol',v)
    def change_bpm(self,v): self.synth.bpm=float(v)
    def show_visual(self):
        if self.visual.isVisible() and self.visual.isFullScreen():
            self.visual.showNormal()
        elif self.visual.isVisible():
            self.visual.showFullScreen()
        else:
            self.visual.show(); self.visual.raise_(); self.visual.activateWindow()
    def refresh_audio_outputs(self):
        self.audio_out.blockSignals(True); self.audio_out.clear()
        self.audio_out.addItem('系统默认', None)
        try:
            devs=[(i,d) for i,d in enumerate(sd.query_devices()) if d['max_output_channels']>0]
            for i,d in devs:
                self.audio_out.addItem(f'{i} · {d["name"]}', i)
            saved=self.audio_settings['device']
            idx=self.audio_out.findData(saved) if saved is not None else 0
            if idx<0: idx=0
            self.audio_out.setCurrentIndex(idx)
        except Exception:
            self.log('音频输出枚举失败：'+traceback.format_exc())
        self.audio_out.blockSignals(False)
    def _audio_out_changed(self, *_):
        dev=self.audio_out.currentData()
        self.audio_settings={'device':dev}
        try: self.audio_settings_file.write_text(json.dumps(self.audio_settings),encoding='utf-8')
        except Exception: pass
        self.synth.output_device=dev
        self.synth.stop(); ok=self.synth.start()
        if not ok: self.log('音频输出打不开：'+self.synth.error)
        else: self.log(f'音频输出切换 -> {self.audio_out.currentText()}')
    def refresh_midi_ports(self):
        previous=self.midi_port.currentData() if hasattr(self,'midi_port') else None
        names=list_ports()
        self.midi_port.blockSignals(True); self.midi_port.clear()
        for i,n in enumerate(names): self.midi_port.addItem(f'{i} · {n}',i)
        if not names: self.midi_port.addItem('未发现 MIDI 输出端口',-1)
        i=self.midi_port.findData(previous)
        if i<0:
            i=0
            # 优先虚拟端口（HandFollow / loopMIDI），跳过系统自带的 GS Wavetable
            for idx,n in enumerate(names):
                low=n.lower()
                if 'wavetable' in low or low.startswith('microsoft gs'): continue
                if 'handfollow' in low or 'loop' in low or 'midi' in low: i=idx; break
            else:
                for idx,n in enumerate(names):
                    low=n.lower()
                    if 'wavetable' not in low and not low.startswith('microsoft gs'): i=idx; break
        self.midi_port.setCurrentIndex(i)
        self.midi_port.blockSignals(False)
        if not names:
            self.midi.close(); self.synth.midi_drums=None
            self.midi_status.setText('未发现 MIDI 端口 · 启动 loopMIDI、创建端口后再刷新')
        elif self.live_on.isChecked():
            self._connect_live_midi()
        else:
            self.midi_status.setText('准备就绪 · 选择 LIVE MIDI 后，手势音符会进入这个端口')
    def _live_project_name(self):
        """读 Ableton 窗口标题，看 Live 当前打开的是哪个工程。"""
        try:
            import ctypes
            from ctypes import wintypes
            found=[]
            @ctypes.WINFUNCTYPE(ctypes.c_bool,wintypes.HWND,wintypes.LPARAM)
            def cb(hwnd,_l):
                if not ctypes.windll.user32.IsWindowVisible(hwnd): return True
                n=ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if n<=0: return True
                buf=ctypes.create_unicode_buffer(n+1)
                ctypes.windll.user32.GetWindowTextW(hwnd,buf,n+1)
                t=buf.value
                if 'Ableton Live' in t: found.append(t)
                return True
            ctypes.windll.user32.EnumWindows(cb,0)
            if found:
                t=found[0]
                for sep in (' - Ableton Live',' \u2013 Ableton Live'):
                    if sep in t: t=t.split(sep)[0]
                return t.strip()
        except Exception:
            pass
        return ''
    def _connect_live_midi(self):
        try:
            idx=self.midi_port.currentData()
            if idx is None or idx<0:
                self.midi.close(); self.synth.midi_drums=None
                self.midi_status.setText('先启动 loopMIDI 并创建虚拟端口，再点刷新。')
                return False
            _port_name = self.midi_port.currentText().lower()
            if 'wavetable' in _port_name or _port_name.startswith('microsoft gs'):
                # 系统 GS 软合成器会通过喇叭再发一层廉价音色/杂音，本地钢琴模式直接跳过
                self.midi.close(); self.synth.midi_drums=None
                self.midi_status.setText('已跳过系统软合成器 · 仅本地钢琴发声')
                self.log(f'MIDI SKIP wavetable idx={idx}')
                return False
            self.midi.open(idx, channel=self.midi_ch.value()-1)
            self.log(f'MIDI OPEN idx={idx} name={self.midi_port.currentText()} handle={self.midi.handle}')
            self.synth.emotion_on=False
            self.synth.music_on=False
            self.synth.perf_enabled=False
            self.synth.midi_drums=self.midi.drum
            _proj=self._live_project_name()
            # 检测到 Ableton Live 才静音本地合成器交给 Live；没开 Live 时保留本地声，避免无声
            self.synth.enabled=not _proj
            if _proj:
                self.midi_status.setText(f'已连接 {self.midi_port.currentText()} · 手势音符 → Live 工程：{_proj}')
            else:
                self.midi_status.setText(f'已连接 {self.midi_port.currentText()} · 未检测到 Live，本地合成器保留发声')
            return True
        except Exception as exc:
            self.midi.close(); self.synth.midi_drums=None
            self.midi_status.setText('MIDI 连接失败：'+str(exc))
            self.log(traceback.format_exc())
            return False
    def toggle_rec(self):
        if self.recorder.running:
            self.recorder.stop()
            self.btn_rec.setText('● 录制手势 MIDI')
            n=len(self.recorder.events)
            self.rec_status.setText(f'已停止 · 记录 {n} 个事件 · 点「导出 .mid」')
            self.log(f'REC stop events={n}')
        else:
            self.recorder.start()
            self._rec_cnt=-1; self._rec_note=None; self._rec_cc_t=0.0
            # 录制一开始就把伴奏进度归零，保证旋律与导出的和弦轨对齐
            self._acc_t0=time.monotonic(); self._acc_bar=-1; self._acc_half=-1
            self.btn_rec.setText('■ 停止录制')
            self.rec_status.setText('录制中… 手左右选和弦内音 / 手上下换八度，完成后点停止')
            self.log('REC start')
    def export_midi(self):
        if self.recorder.running:
            self.recorder.stop(); self.btn_rec.setText('● 录制手势 MIDI')
        if len(self.recorder.events)<2:
            self.rec_status.setText('没录到旋律：先点「▶ 播放伴奏」（会自动录制），弹完再导出')
            self.log('MIDI SKIP no melody events')
            return
        out_dir=r'D:\events\20261107-COS-AI-TechArt-Night\midi'
        name='handfollow_'+datetime.datetime.now().strftime('%H%M%S')+'.mid'
        path=os.path.join(out_dir,name)
        chords,bass=self._chord_track()
        # 三条轨分别给不同声像，避免听感一片“单声道”
        chords=[(0.0,0xB0,10,86)]+chords
        bass=[(0.0,0xB0,10,58)]+bass
        # 顺序即谱面上下顺序：旋律在最上，伴奏在下，低音垫底
        res=self.recorder.save_multi(path,[('HandFollow 旋律',self.recorder.events),
                                           ('Chords 伴奏',chords),
                                           ('Bass 低音',bass)],bpm=112.0)
        if res:
            self.rec_status.setText(f'已导出 · 3 轨（旋律在上/伴奏在下/低音）· 32 小节 · {path}')
            self.log(f'MIDI FILE {path} events={res[1]} dur={res[2]:.1f}')
        else:
            self.rec_status.setText('导出失败：没有可写的事件')
    def toggle_accomp(self):
        """一键播放钢琴伴奏（I–V–vi–IV，每小节一个和弦）。"""
        if getattr(self,'_acc_on',False):
            self._acc_on=False
            self.synth.voices_off(); self._acc_voices=()
            self.btn_acc.setText('▶ 播放伴奏')
            self.rec_status.setText('伴奏已停止')
            self.chord_label.setText('当前和弦  —')
        else:
            self._acc_on=True; self._acc_t0=time.monotonic(); self._acc_bar=-1; self._acc_half=-1
            self._acc_voices=()
            self.btn_acc.setText('■ 停止伴奏')
            self.rec_status.setText('伴奏播放中 · 按「● 录制手势 MIDI」开始弹')
            # 卷帘数据：32 小节预置和弦 + 实时旋律
            self._roll_chords=events_to_notes(self._chord_track()[0])
            self._roll_mel=[]; self._roll_prev=None
            self.visual.set_roll(self._roll_chords,self._roll_mel,0.0,self._acc_name(0))
            # 点伴奏就开始录，避免弹完才发现没按录制
            if not self.recorder.running:
                self.toggle_rec()
                self.rec_status.setText('伴奏播放中 · 已在录制，手左右选音 / 上下换八度')
    def _acc_tick(self):
        if not getattr(self,'_acc_on',False):
            return
        bar=4*60.0/112.0
        el=time.monotonic()-self._acc_t0
        idx=int(el/bar)
        if idx!=getattr(self,'_acc_bar',-1):
            self._acc_bar=idx
            ch=self._acc_prog(idx)
            # 伴奏：短促的钢琴敲击（和弦 + 低音 + 后半拍高音）
            self._acc_voices=()
            for n in ch:
                self.synth.preview_note(n-12,78)
            self.synth.preview_note(ch[0]-24,80)
            name=self._acc_name(idx)
            self._acc_chord=name
            self.chord_label.setText(f'当前和弦  {name}   （第 {idx%8+1}/8 小节 · 循环）')
        half=idx*2+(1 if el%bar>=bar*0.5 else 0)
        if half!=getattr(self,'_acc_half',-1):
            self._acc_half=half
            if el%bar>=bar*0.5:
                self.synth.preview_note(self._acc_prog(idx)[-1]-12,58)
        if self.visual.isVisible():
            self.visual.set_roll(getattr(self,'_roll_chords',[]),
                                 getattr(self,'_roll_mel',[]),
                                 el, getattr(self,'_acc_chord','—'))
    def _cur_chord(self):
        """当前小节的和弦（与伴奏/导出用同一张表）。"""
        t0=getattr(self,'_acc_t0',None)
        if t0 is None:
            return self._acc_prog(0)
        idx=int((time.monotonic()-t0)/(4*60.0/112.0))
        return self._acc_prog(max(0,idx))
    def _hand_note(self):
        """手左右选和弦内音、上下换八度 —— 永远落在和弦里，不会跑调。"""
        ch=self._cur_chord()
        x=max(0.0,min(1.0,getattr(self,'_hx',0.5)))
        y=max(0.0,min(1.0,getattr(self,'_hy',0.5)))
        scale=self._jazz_scale(ch) if getattr(self,'_jazz',False) else list(ch)
        tone=scale[min(len(scale)-1,int(x*len(scale)))]
        octv=2 if y<0.36 else (1 if y<0.68 else 0)
        return tone+12*octv
    def _jazz_scale(self,ch):
        """即兴模式：蓝调音阶 1-b3-4-#4-5-b7，外音明显，爵士/布鲁斯味。"""
        root=ch[0]
        return [root+d for d in (0,3,5,6,7,10)]
    def toggle_jazz(self):
        self._jazz=not getattr(self,'_jazz',False)
        self.btn_jazz.setText('JAZZ 即兴 ✓' if self._jazz else 'JAZZ 即兴')
        self.rec_status.setText('即兴模式：蓝调音阶（b3/#4/b7），明显离调' if self._jazz
                                else '和弦内音模式：怎么动都和谐')
    def toggle_fingers(self):
        self._fingers_on=not getattr(self,'_fingers_on',False)
        self.btn_fingers.setText('五指和弦 ✓' if self._fingers_on else '五指和弦')
        self.rec_status.setText('五指和弦：伸哪根手指响哪个音（最多 5 个同时）' if self._fingers_on
                                else '单音模式：只有手腕选的那一个音')
    def _hand_note_tick(self):
        note=self._hand_note()
        now=time.monotonic()
        if note!=getattr(self,'_nh',None) and now-getattr(self,'_nh_t',0.0)>0.10:
            self._nh=note; self._nh_t=now
            self.log(f'HAND NOTE {note} jazz={getattr(self,"_jazz",False)}')
            if getattr(self,'_acc_on',False) or self.recorder.running:
                self.synth.melody_on(note,92)   # 单音通道：不会叠加多个旋律音
            # 卷帘：把换音记成音符块
            if getattr(self,'_acc_on',False):
                prev=getattr(self,'_roll_prev',None)
                if prev is not None:
                    self._roll_mel.append((prev[0],prev[1],max(0.06,now-prev[2])))
                    del self._roll_mel[:-300]
                self._roll_prev=(now-self._acc_t0,note,now)
        ch=self._cur_chord()
        if self.visual.isVisible():
            _y=max(0.0,min(1.0,getattr(self,'_hy',0.5)))
            _o=2 if _y<0.36 else (1 if _y<0.68 else 0)
            _fn=[ch[0]-12+12*_o]+[ch[min(i,len(ch)-1)]+12*_o for i in range(4)]
            _t0=getattr(self,'_acc_t0',None)
            _idx=0 if _t0 is None else max(0,int((time.monotonic()-_t0)/(4*60.0/112.0)))
            self.visual.set_harmony(list(ch),self._nh if self.recorder.running or getattr(self,'_acc_on',False) else None,
                                    self._acc_name(_idx),_fn)
    def _finger_note_tick(self,levels,thumb=False):
        """每根伸直的指头 = 当前和弦里的一个音（食指根音 / 中指三音 / 无名指五音 / 小指七音）。"""
        if not (getattr(self,'_acc_on',False) or self.recorder.running) or not getattr(self,'_fingers_on',False):
            for _n in getattr(self,'_fnotes',{}).values(): self.synth.voice_off(_n)
            self._fnotes={}
            return
        ch=self._cur_chord()
        y=max(0.0,min(1.0,getattr(self,'_hy',0.5)))
        octv=2 if y<0.36 else (1 if y<0.68 else 0)
        held=getattr(self,'_fnotes',{})
        main=getattr(self,'_nh',None)
        for i in range(min(4,len(levels))):
            note=ch[min(i,len(ch)-1)]+12*octv
            if note==main:      # 和主音重复时交给主音，避免互相关掉
                continue
            if levels[i]<0.45:
                if held.get(i)!=note:
                    if i in held:self.synth.voice_off(held[i])
                    held[i]=note; self.synth.voice_on(note,88)
            elif i in held:
                self.synth.voice_off(held.pop(i))
        # 拇指 = 根音低八度（key 4），张开手掌时补上低音
        if thumb:
            tn=ch[0]-12+12*octv
            if tn!=main and held.get(4)!=tn:
                if 4 in held:self.synth.voice_off(held[4])
                held[4]=tn; self.synth.voice_on(tn,84)
        elif 4 in held:
            self.synth.voice_off(held.pop(4))
        self._fnotes=held
    def _rec_capture(self,levels,pan):
        if not self.recorder.running:
            return
        _now=time.monotonic()
        note=getattr(self,'_nh',None)
        if note!=getattr(self,'_rec_note',None) and _now-getattr(self,'_rec_note_t',0.0)>0.04:
            if getattr(self,'_rec_note',None) is not None:
                self.recorder.note_off(self._rec_note)
            self._rec_note=note
            self._rec_note_t=_now
            if note is not None:
                self.recorder.note_on(note,92)
        if _now-getattr(self,'_rec_cc_t',0.0)>0.08:
            self._rec_cc_t=_now
            self.recorder.cc(10,int(127*max(0.0,min(1.0,pan))))
    def _chord_track(self,bpm=112.0):
        """预设伴奏：32 小节，严格 8 小节循环（C-G-Am7-Fmaj7）铺满。"""
        bar=4*60.0/bpm
        chords=[]; bass=[]
        for b in range(32):
            t0=b*bar
            ch=ACC_PATS[b%4][1]
            # 和弦整体低一个八度，给旋律留出上方空间
            for n in ch:
                chords.append((t0,0x90,n-12,78)); chords.append((t0+bar*0.97,0x80,n-12,0))
            root=ch[0]-24
            bass.append((t0,0x90,root,80)); bass.append((t0+bar*0.97,0x80,root,0))
            # 每小节后半拍加一个分解和弦高音（仍在伴奏音区内）
            hi=ch[-1]-12
            chords.append((t0+bar*0.5,0x90,hi,66)); chords.append((t0+bar*0.75,0x80,hi,0))
        return chords,bass
    def _acc_prog(self,idx):
        return ACC_PATS[idx%4][1]
    def _acc_name(self,idx):
        return ACC_PATS[idx%4][0]
    def _midi_port_changed(self,_index):
        if self.live_on.isChecked(): self._connect_live_midi()
    def _midi_channel_changed(self,_value):
        if self.live_on.isChecked(): self._connect_live_midi()
    def toggle_live(self,on):
        self.log(f'FREE PLAY TOGGLE on={on}')
        self._sync_mode_panels()
        if on:
            # FREE PLAY：不播放原曲，手势发声并发 MIDI
            self.synth.music_on=False
            self.synth.enabled=True
            if hasattr(self,'play_btn'): self.play_btn.setText('▶ PLAY')
            self._mode_off('live')
            self.live_config.setVisible(True)
            self._connect_live_midi()
            self.sound_status.setText('FREE PLAY · 手势弹音并发送 MIDI')
        else:
            self.midi.close(); self.synth.midi_drums=None
            self.synth.enabled=False
            self.live_config.setVisible(False)
            self.midi_status.setText('MIDI 输出已关闭')
            if hasattr(self,'sound_status'):
                self.sound_status.setText('选择 PLAY TRACK 或 FREE PLAY')
    def feed_sound(self,hands):
        # Use both visible hands for the instrument: left hand shapes harmony,
        # right hand plays the melody. Fall back to the tracked hand when only one is visible.
        visible=[h for h in hands if 0<=time.monotonic()-h.get('stamp',0)<=.35]
        visible.sort(key=lambda h:h['points'][0][0])
        left=visible[0] if len(visible)>1 else None
        right=visible[-1] if len(visible)>1 else None
        hand=right or self.motion.selected or (visible[0] if visible else None)
        if time.monotonic()-getattr(self,'_dbg_f',0.0)>1.0:
            self._dbg_f=time.monotonic()
            try: self.camera.log(f'HANDS visible={len(visible)} total={len(hands)} has={1 if hand else 0}')
            except Exception: pass
        if hand:
            levels=([0.0,0.0,0.0,0.0] if getattr(self,'_corner_active',False) else hand['values']); self._curls=list(levels); pan=1.0-hand['points'][0][0]
            self._fingers=0 if getattr(self,'_corner_active',False) else hand.get('fingers',0)
            wrist_y=hand['points'][0][1]
            # 预览画面是水平镜像的，这里也镜像一次，保证「画面左边 = 低音」
            self._hx=1.0-hand['points'][0][0]; self._hy=wrist_y
            self._hand_note_tick()
            self._finger_note_tick(levels,hand.get('thumb',False))
            harmony=left or hand
            harmony_levels=harmony['values']
            self.synth.update(levels,pan=pan)
            self._rec_capture(levels,pan)
            # Left palm openness selects major/minor character and controls the bed.
            harmony_open=1.0-sum(harmony_levels)/len(harmony_levels)
            self.synth.minor = harmony_open < 0.48
            self.synth.openness = 0.8*self.synth.openness + 0.2*harmony_open
            openness=1.0-sum(levels)/len(levels)
            # ---- DJ 手势：位置决定滤波方向 / 握拳 EQ kill ----
            self.synth.set_wrist(wrist_y)
            fist=all(v>0.80 for v in levels)
            self.synth.eq_fist=0.0   # 握拳不再触发 EQ KILL
            self._fist_now=fist
            now_fist=time.monotonic()
            live=self.fx_armed()
            if fist and not self._fist_prev:
                if now_fist-self._last_fist_t<0.45:
                    # 双击握拳 = 节拍切片；长度由触发前伸出的手指数决定
                    if live:
                        if self.synth.stutter_on:
                            self.synth.toggle_stutter()
                        else:
                            self.synth.set_repeat({1:0.50,2:0.25,3:0.125,4:0.0625}.get(getattr(self,'_ext_cache',2),0.25))
                    self._last_fist_t=0.0
                else:
                    self._last_fist_t=now_fist
            self._fist_prev=fist
            # ---- 手指数 = 五种风格效果：1 FILTER / 2 ROCK / 3 HIP-HOP / 4 JAZZ / 5 CLASSICAL ----
            ext4=sum(1 for v in levels[:4] if v<0.35)
            _p=hand['points']; _asp=hand.get('aspect',4/3)
            _t2,_t4,_p17=_p[2],_p[4],_p[17]
            _thumb=math.hypot((_t4[0]-_p17[0])*_asp,_t4[1]-_p17[1])>math.hypot((_t2[0]-_p17[0])*_asp,_t2[1]-_p17[1])*1.02
            raw=0 if fist else ext4+(1 if _thumb else 0)
            if raw==getattr(self,'_genre_raw',-1): self._genre_n=getattr(self,'_genre_n',0)+1
            else: self._genre_raw=raw; self._genre_n=1
            if self._genre_n>=4 and raw!=getattr(self,'_genre_raw_applied',-1) and not getattr(self,'style_lock',False) and not getattr(self,'_corner_active',False):
                gsel=FINGER2G.get(raw,raw) if self.music_on.isChecked() else raw
                self._genre_raw_applied=raw
                if gsel!=self.synth.genre: self.synth.genre=gsel
                if self.music_on.isChecked():
                    _nm,_col=TRACK_META.get(gsel,('',None))
                    if _col: self._flash_fx(_nm,'音效预设叠加在原曲上',_col,1.4)
                elif gsel in GENRE_META:
                    _nm,_col=GENRE_META[gsel]; self._flash_fx(_nm,EFFECT_DESC[_nm],_col,1.4)
            # ---- 现场互动 1：横向快速搓碟（慢速移动不触发，避免误触成故障声）----
            wx=hand['points'][0][0]; prev_wx=getattr(self,'_wx',wx); prev_t=getattr(self,'_wx_t',now_fist)
            dt=max(0.008,now_fist-prev_t)
            vx=(wx-prev_wx)/dt
            self._vx=0.6*getattr(self,'_vx',0.0)+0.4*vx
            self.synth.motion=min(1.0,abs(self._vx)/1.4)   # 手越快，混响越强（DJ 甩动感）
            # ---- 动作特征：上下滑 / 画圈 / 捏合 ----
            _prev_wy=getattr(self,'_wy',wrist_y)
            self._vy=0.6*getattr(self,'_vy',0.0)+0.4*((wrist_y-_prev_wy)/dt)
            self._wy=wrist_y
            self.synth.slide=float(max(-1.0,min(1.0,-self._vy*0.85)))
            _ang=math.atan2(wrist_y-0.5,wx-0.5)
            _d=_ang-getattr(self,'_ang_prev',_ang)
            _d=(_d+math.pi)%(2*math.pi)-math.pi
            self._ang_prev=_ang
            self._spin=getattr(self,'_spin',0.0)*0.992+(abs(_d) if abs(_d)<1.2 else 0.0)
            if self._spin>6.2: self.synth.circle=1.0; self._spin=0.0
            self.synth.circle=max(0.0,getattr(self.synth,'circle',0.0)*0.965)
            _p5,_p8=_p[5],_p[8]
            _palm=max(1e-4,math.hypot((_p5[0]-_p17[0])*_asp,_p5[1]-_p17[1]))
            _pd=math.hypot((_p8[0]-_t4[0])*_asp,_p8[1]-_t4[1])/_palm
            _pn=float(max(0.0,min(1.0,1.0-(_pd-0.20)/0.70)))
            self.synth.pinch=0.65*float(getattr(self.synth,'pinch',0.0))+0.35*_pn
            if now_fist-getattr(self,'_dbg_t',0.0)>0.5:
                self._dbg_t=now_fist
                try:
                    with open(r'C:\Users\west\Documents\Trae-CN\temp_20261102_01\hf_dbg.txt','a') as _fh:
                        _fh.write(f'{now_fist:.1f} pinch={self.synth.pinch:.2f} slide={self.synth.slide:.2f} motion={self.synth.motion:.2f} pd={_pd:.2f} palm={_palm:.3f} pts={len(_p)}\n')
                except Exception: pass
            # ---- 四个角 = 四种表演预设 ----
            cx=(0.5-wx)*2.0; cy=(wrist_y-0.5)*2.0      # 预览画面是镜像的，左右要翻回来
            corner=None; camt=0.0
            if fist and abs(cx)>0.34 and abs(cy)>0.20: self._corner_n=getattr(self,'_corner_n',0)+1
            else: self._corner_n=0
            if self._corner_n>=3:
                camt=min(1.0,(min(abs(cx),abs(cy))-0.20)/0.40)
                corner=('top' if cy<0 else 'bot')+'_'+('left' if cx<0 else 'right')
            preset=None   # 手势不再触发 TAPE / RISER / BASS KILL / GATE 音效
            self.synth.corner=None; self.synth.corner_amt=0.0; self._corner_active=False
            if False and getattr(self.synth,'circle',0.0)>0.55:
                self.synth.corner='riser'; self.synth.corner_amt=min(1.0,self.synth.circle)
            if preset=='tape' and self.synth.music_on:
                self.synth.scratch_rate=max(0.03, 1.0-0.97*camt)   # 左上：唱盘刹车，离开自动恢复
                self.synth._scratch_until=now_fist+0.25
            elif getattr(self,'_corner_prev',None)=='tape':
                self.synth.scratch_rate=1.0; self.synth._scratch_until=0.0
            self._corner_prev=preset
            self._wx=wx; self._wx_t=now_fist
            # ---- 情感创作：手的高度决定明暗，速度+张开度决定激动程度 ----
            # ---- 情感创作：手的高度决定明暗，速度+张开度决定激动程度 ----
            if self.synth.emotion_on:
                valence=max(0.0,min(1.0,0.5+(0.5-wrist_y)*0.9))
                arous=max(0.0,min(1.0,0.30*openness+0.60*min(1.0,abs(self._vx)/1.2)))
                self.synth.val=0.85*self.synth.val+0.15*valence
                self.synth.arousal=0.85*self.synth.arousal+0.15*arous
            self._scratch_frames= (getattr(self,'_scratch_frames',0)+1) if (live and abs(self._vx)>1.0) else 0
            if self._scratch_frames>=3:
                self.synth.scratch_rate=max(-2.2,min(2.2,self._vx*2.5))
                self.synth._scratch_until=now_fist+0.22
            # ---- 现场互动 2：双手握拳 = drop（音量瞬压）----
            # 双手握拳 = DROP；只detect到一只手时，握拳快速下压也能触发（单手兜底）
            wy_prev=getattr(self,'_wy_prev',wrist_y); wy_t=getattr(self,'_wy_t',now_fist)
            wy_vel=(wrist_y-wy_prev)/max(0.008,now_fist-wy_t)
            self._wy_prev=wrist_y; self._wy_t=now_fist
            # 握拳快速下挥 = BACKSPIN（DJ 倒转唱盘），复用搓碟通道
            if live and fist and wy_vel>1.2 and self.synth.music_on:
                self.synth.scratch_rate=-1.8
                self.synth._scratch_until=now_fist+0.40
            if False:
                self._drop_until=now_fist+0.30
            two_fist=False
            self.synth.set_drop(False)
            if not getattr(self,'_was_present',False): self._present_since=now_fist
            self._was_present=True
            if not fist:
                self._ext_cache=sum(1 for v in levels if v<0.35)
            self._last_quality=chord_quality(openness)
            if self.midi.handle is not None:
                root_midi=root_from_y(harmony['points'][0][1])
                quality=chord_quality(harmony_open)
                # 下一个 16 分网格时间（对齐鼓机）
                kick_t=getattr(self.synth,'_kick_t',0.0)
                bpm=getattr(self.synth,'bpm',120.0)
                if kick_t and self.synth.drums_enabled:
                    ivl=60.0/bpm/4.0
                    now=time.monotonic()
                    next_grid=kick_t+(int((now-kick_t)/ivl)+1)*ivl
                else:
                    next_grid=None
                # 指尖 Y（8/12/16/20 = 食/中/无名/小），决定各音的音高
                try:
                    pts=hand['points']
                    tips=[pts[8][1],pts[12][1],pts[16][1],pts[20][1]]
                except Exception:
                    tips=None
                self.midi.update(levels,openness,pan,root_midi=root_midi,quality=quality,next_grid=next_grid,tips=tips)
        else:
            # ---- 现场互动 3：手甩出画面 = 回声甩出去 ----
            now_gone=time.monotonic()
            held=now_gone-getattr(self,'_present_since',now_gone)
            if (self.fx_armed() and getattr(self,'_was_present',False) and held>0.6
                    and abs(getattr(self,'_vx',0.0))>0.8 and now_gone-getattr(self,'_last_throw_t',0.0)>1.0):
                self.synth.trigger_throw(1.0)
                self._last_throw_t=now_gone
            self._was_present=False; self._vx=0.0; self._wx_t=0.0; self._wy_t=0.0
            self.synth.set_drop(False)
            self.synth.release()
            self._fist_now=False
            self._corner_prev=None
            levels=[0.0,0.0,0.0,0.0]; openness=0.0; pan=0.5; self._fingers=0
            if getattr(self,'recorder',None) is not None and self.recorder.running:
                if getattr(self,'_rec_note',None) is not None:
                    self.recorder.note_off(self._rec_note); self._rec_note=None
                for _n in getattr(self,'_rec_chord',()):
                    self.recorder.note_off(_n)
                self._rec_chord=()
                if getattr(self,'_nh',None) is not None:
                    self.synth.melody_off()
                self._rec_cnt=-1; self._nh=None
            for _n in getattr(self,'_fnotes',{}).values():self.synth.voice_off(_n)
            self._fnotes={}; self._roll_prev=None
            if self.midi.handle is not None:
                self.midi.update(levels,0.0,0.5)
        self.visual.update_data(levels,openness,pan,
                                self._vj_scene_label(),self.midi.active_notes(),
                                kick_t=getattr(self.synth,'_kick_t',0.0),
                                snare_t=getattr(self.synth,'_snare_t',0.0),
                                fingers=getattr(self,'_fingers',0),
                                bpm=getattr(self.synth,'bpm',120.0),
                                quality=getattr(self,'_last_quality','maj'))
        if self.midi.handle is not None and time.monotonic()-getattr(self,'_midi_log_t',0.0)>2.0:
            self._midi_log_t=time.monotonic()
            self.log(f'MIDI OUT active={self.midi.active_notes()} exp={getattr(self.midi,"last_expression",0)} pan={getattr(self.midi,"last_pan",0)}')
    def _vj_scene_label(self):
        """VJ 左上角显示当前在播什么，而不是旧的 SYNTH 场景名。"""
        try:
            if self.live_on.isChecked():
                return 'LIVE MIDI · HAND PERFORMANCE'
            name = self.music_file.currentData() if hasattr(self, 'music_file') else ''
            if name and self.synth.music_on:
                return os.path.splitext(os.path.basename(name))[0]
            return 'PLAY TRACK · 待播放'
        except Exception:
            return 'HAND FOLLOW'
    def cancel_binding(self):self.motion.binding=False;self.motion.start_after_bind=False
    def record_closed(self):
        self.motion.record_closed(time.monotonic()); self.link.message='握拳姿态已记录，可以继续跟随'
    def edit_settings(self):
        if self.link.armed or self.link.pending: raise ValueError('先停止输出，再修改端点')
        dialog=QtWidgets.QDialog(self); dialog.setWindowTitle('四指端点'); layout=QtWidgets.QGridLayout(dialog); fields=[]
        layout.addWidget(self.label('适用于已核对的机械结构；减小脉宽使手指弯曲。'),0,0,1,3)
        layout.addWidget(self.label('完全伸直 / µs'),1,1);layout.addWidget(self.label('名义90° / µs'),1,2)
        for i,name in enumerate(['INDEX','MIDDLE','RING','PINKY']):
            layout.addWidget(self.label(name),i+2,0); pair=[]
            for j,key in enumerate(['zero','fist']):
                spin=QtWidgets.QSpinBox();spin.setRange(500,2500);spin.setValue(int(self.settings[key][i]));layout.addWidget(spin,i+2,j+1);pair.append(spin)
            fields.append(pair)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Save|QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons,6,0,1,3); buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject)
        if dialog.exec():
            z=[str(p[0].value()) for p in fields];f=[str(p[1].value()) for p in fields];endpoint_config(z,f)
            self.settings.update(zero=z,fist=f); self.settings_file.write_text(json.dumps(self.settings,indent=2),encoding='utf-8')
    def update_firmware(self):
        port=self.ports.currentData()
        if not port:raise ValueError('请先CONNECT ESP32 并刷新串口')
        if QtWidgets.QMessageBox.question(self,'更新 ESP32','将停止输出，备份板内主程序，再安装最快响应版本。仅适用于已经运行配套 MicroPython 程序的 ESP32。继续？')!=QtWidgets.QMessageBox.StandardButton.Yes:return
        self.link.disconnect();self.update_result=None
        def run():
            try:
                import update_speed
                update_speed.ROOT=ROOT; update_speed.BACKUPS=DATA/'backups';update_speed.main(port)
                self.update_result='更新成功：已确认 V2 FAST，可重新连接并开始跟随'
            except Exception as exc:self.update_result='更新未完成：'+str(exc);self.log(traceback.format_exc())
        self.update_thread=threading.Thread(target=run,daemon=True);self.update_thread.start()
    def draw(self, rgb):
        import cv2
        image=cv2.flip(rgb,1).copy();h,w=image.shape[:2]
        selected=self.motion.selected
        if selected and self.motion.valid and 0<=time.monotonic()-selected['stamp']<=.35:
            points=[(int((1-x)*w),int(y*h)) for x,y in selected['points']]
            colors=[(255,192,80),(99,205,255),(90,225,157),(247,137,198),(167,155,255),(140,179,240)]
            for chain,color in zip(CHAINS,colors):
                for a,b in zip(chain,chain[1:]):cv2.line(image,points[a],points[b],color,2,cv2.LINE_AA)
            for p in points:cv2.circle(image,p,3,(250,250,255),-1,cv2.LINE_AA)
            levels=self.synth.snapshot()
            openness=1.0-sum(levels)/len(levels)
            # 手掌 aura：颜色随大小调（大调暖 / 小调冷），透明度随张开度
            center=points[9]   # 中指指根，近似掌心
            aura_color=(255,200,130) if not getattr(self.synth,'minor',False) else (150,175,255)
            overlay=image.copy()
            cv2.circle(overlay,center,int(60+openness*120),aura_color,-1,cv2.LINE_AA)
            cv2.addWeighted(overlay,0.18*openness,image,1-0.18*openness,0,image)
            wrist=points[0]
            for i,level in enumerate(levels):
                x,y=points[(8,12,16,20)[i]]
                if level>.12 and self.synth.enabled:
                    # 指尖发光
                    glow=image.copy()
                    cv2.circle(glow,(x,y),int(8+level*34),colors[i],-1,cv2.LINE_AA)
                    cv2.addWeighted(glow,0.5*level,image,1-0.5*level,0,image)
                    cv2.circle(image,(x,y),3,(255,255,255),-1,cv2.LINE_AA)
                    dx,dy=x-wrist[0],y-wrist[1];norm=math.hypot(dx,dy) or 1
                    cv2.putText(image,NAMES[i],(int(x+dx/norm*30)+4,int(y+dy/norm*30)-4),
                                cv2.FONT_HERSHEY_SIMPLEX,.8,colors[i],2,cv2.LINE_AA)
        q=QtGui.QImage(image.data,w,h,image.strides[0],QtGui.QImage.Format.Format_RGB888).copy()
        pix=QtGui.QPixmap.fromImage(q).scaled(self.preview.size(),QtCore.Qt.AspectRatioMode.KeepAspectRatio,QtCore.Qt.TransformationMode.FastTransformation)
        self.preview.setPixmap(pix)
    def tick(self):
        now=time.monotonic()
        self._acc_tick()
        if self.restarting_at is not None:
            if self.camera.close():self.launch_camera()
        elif self.camera:
            result=self.camera.latest()
            if result and result[0]!=self.last_frame:
                self.last_frame,stamp,self.rgb,hands=result
                completed=self.motion.accept(hands,now)
                try:
                    self.feed_sound(hands)
                except Exception:
                    if time.monotonic()-getattr(self,'_dbg_e',0.0)>1.0:
                        self._dbg_e=time.monotonic()
                        try: self.camera.log('FEED ERR '+traceback.format_exc())
                        except Exception: pass
                if completed and self.motion.start_after_bind:self.perform(self.link.begin)
            preview=self.camera.latest_preview()
            if preview and preview[0]!=self.last_preview:
                self.last_preview,stamp,self.rgb=preview
                self.draw(self.rgb)
        self.link.tick(now)
        if now-self.last_ui<.08:return
        self.last_ui=now
        _t0=getattr(self,'_acc_t0',None)
        _i=0 if _t0 is None else max(0,int((time.monotonic()-_t0)/(4*60.0/112.0)))
        _nm=self._acc_name(_i)
        if hasattr(self,'chord_big'):
            # 只反映你自己弹的旋律：没弹就显示 —
            self.chord_big.setText(_nm if getattr(self,'_nh',None) is not None else '—')
        if hasattr(self,'fx_big'):
            _n=getattr(self,'_nh',None)
            if _n is not None:
                _pc=('C','C#','D','D#','E','F','F#','G','G#','A','A#','B')
                self.fx_big.setText(f'{_pc[int(_n)%12]}{int(_n)//12-1}')
            else:
                self.fx_big.setText('—')
        if hasattr(self,'coach_now'):
            _base=f'第 {_i%8+1}/8 小节 · 循环'
            _act=self.action_text()
            if _act:
                self.coach_now.setText(f'{_base}   {_act[0]}')
                self.coach_now.setStyleSheet(f'font-size:21px;font-weight:900;color:{_act[1]};letter-spacing:1px;')
            else:
                self.coach_now.setText(_base)
                self.coach_now.setStyleSheet('font-size:15px;font-weight:700;color:#B6FF3B;letter-spacing:1px;')
            self.coach_tip.setText(self.coach_hint())
        if hasattr(self,'music_bar'): self.update_progress()
        updating=self.update_thread is not None and self.update_thread.is_alive()
        if not self.link.serial and not updating and now-self.last_ports>2:self.refresh_ports()
        if self.update_result:
            self.link.message=self.update_result;self.update_result=None
        m=self.motion
        self.status.setText('正在备份和更新 ESP32，请勿拔线…' if updating else self.link.message+ (f' · 已接收 {self.link.acked} 帧' if self.link.armed else ''))
        self.speed.setText('电脑端：直接响应 · 板端：'+('最快响应' if self.link.fast else '仍有限速，请更新' if self.link.connected else '未连接'))
        self.connect_button.setText('断开 ESP32' if self.link.serial else 'CONNECT ESP32')
        self.connect_button.setEnabled(not updating and (bool(self.link.serial) or bool(self.ports.currentData())));self.ports.setEnabled(not self.link.serial and not updating);self.refresh.setEnabled(not self.link.serial and not updating)
        for control in (self.camera_select,self.camera_mode,self.model_select,self.retry):control.setEnabled(self.restarting_at is None)
        self.start.setText('连续跟随中' if m.following else '继续跟随' if m.holding and m.bound else '开始跟随' if m.bound else 'BIND & FOLLOW')
        self.start.setEnabled(self.link.connected and self.confirmed.isChecked() and not(m.following or m.binding or self.link.pending or updating))
        self.pause.setEnabled(m.following);self.zero.setEnabled(self.link.connected and not self.link.pending and not updating)
        self.range.setEnabled(not(m.following or m.binding or self.link.pending or updating));self.confirmed.setEnabled(not self.link.armed)
        self.rebind.setEnabled(not(m.following or m.binding or self.link.pending or updating));self.closed.setEnabled(m.bound and not m.following and m.valid)
        self.update_button.setEnabled(not updating);self.stop.setEnabled(not updating)
        self.progress.setVisible(m.binding);self.progress.setValue(int(m.progress*100));self.cancel.setVisible(m.binding)
        if self.synth.error:self.sound_status.setText(self.synth.error)
        elif self.live_on.isChecked():self.sound_status.setText('LIVE MIDI · 手指弹奏音符 · Ableton 工程由 Live 播放')
        elif not self.synth.music_on:self.sound_status.setText('选择 PLAY TRACK 或 LIVE MIDI')
        else:self.sound_status.setText('TRACK MODE')
        if self.synth.music_on and hasattr(self,'g_gesture'):
            _raw=int(getattr(self.visual,'fingers',0) or 0)
            _g=FINGER2G.get(_raw,_raw)
            _nm=TRACK_META.get(_g,('—',''))[0]
            self.g_gesture.setText(f'GESTURE · {self.gesture_label()}  →  {_nm}' if _raw else 'GESTURE · 举起手 · 手指数量决定音效引擎')
        if self.midi.handle is not None:
            self.midi_status.setText(f'已发送到 {self.midi_port.currentText()} · 通道 {self.midi_ch.value()} · 和弦 {self.midi.chord_display()}')
        pose_visible=m.selected is not None and 0<=now-m.last_pose<=.35
        for b,v,target,sent in zip(self.bars,m.observed,self.output_labels,m.targets):
            b.setRange(0,m.limit);b.setValue(round(v));b.setFormat('%v°' if pose_visible else '未识别')
            target.setText(f'目标 {sent:.0f}°' if self.link.armed and self.link.connected else '—')
        if self.restarting_at is not None:
            self.vision.setText('正在释放旧摄像头…' if now-self.restarting_at<6 else '摄像头驱动未响应：请退出本应用及系统「相机」，再重新打开本应用')
        elif self.camera and self.camera.error:self.vision.setText(self.camera.error)
        elif m.binding:self.vision.setText('张开选中的手掌，保持约一秒 · 正在绑定')
        elif not m.valid or now-m.last_pose>.35:self.vision.setText('未看清手掌 · 保持位置，恢复识别后自动继续' if m.following else 'SHOW YOUR HAND')
        else:
            self.vision.setText(f'HAND {m.count} · {self.gesture_label()} · FINGERS {"/".join(str(int(v*100)) for v in (getattr(self,"_curls",None) or self.synth.snapshot()))}')
    def closeEvent(self,event):
        if self.update_thread is not None and self.update_thread.is_alive():
            QtWidgets.QMessageBox.information(self,'更新中','正在更新板内程序，请等待完成后关闭。');event.ignore();return
        self.timer.stop(); self.link.disconnect()
        self.synth.stop(); self.midi.close(); self.visual.close()
        if self.camera:self.camera.close()
        event.accept()

def focus_existing():
    """把已运行的窗口拉到前台；找不到返回 False。"""
    try:
        import ctypes
        u=ctypes.windll.user32
        for title in (f'HAND FOLLOW {VERSION} · LIVE MIDI + VJ','HAND FOLLOW 1.5.2 · LIVE AUDIO FX','灵巧手跟随'):
            h=u.FindWindowW(None,title)
            if h:
                u.ShowWindow(h,9); u.SetForegroundWindow(h)
                return True
    except Exception:
        pass
    return False

def main():
    app=QtWidgets.QApplication(sys.argv);app.setApplicationName('灵巧手跟随')
    app.setFont(QtGui.QFont('Microsoft YaHei UI',10))
    server=QtNetwork.QLocalServer()
    if not '--demo' in sys.argv:
        socket=QtNetwork.QLocalSocket();socket.connectToServer('HandFollow-1.5-'+os.environ.get('USERNAME','user'))
        if socket.waitForConnected(300):
            # 已有实例在运行：拉到前台，不静默退出
            if not focus_existing():
                QtWidgets.QMessageBox.information(None,'灵巧手跟随','应用已经打开，请切换到现有窗口。')
            return
        server.listen('HandFollow-1.5-'+os.environ.get('USERNAME','user'))
    window=Window(demo='--demo' in sys.argv);window.show()
    if '--snapshot' in sys.argv:
        QtCore.QTimer.singleShot(400,lambda:(window.grab().save(sys.argv[sys.argv.index('--snapshot')+1]),app.quit()))
    sys.exit(app.exec())

if __name__=='__main__':
    try:main()
    except Exception:
        traceback.print_exc()
        if sys.platform=='win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'启动失败，详情保存在：'+str(DATA/'运行日志.txt'),'灵巧手跟随',16)
        raise
