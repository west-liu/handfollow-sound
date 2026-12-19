import os, sys, threading, time, traceback
from pathlib import Path
from core import hand

# Avoid GPU-dependent format conversion in Windows Media Foundation. Set before
# cv2 is imported anywhere, including the GUI's drawing code.
if sys.platform == 'win32':
    os.environ.setdefault('OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS', '0')


def frame_is_dark(frame):
    """Treat sustained near-black input as a diagnostic, not a hand pose."""
    import numpy as np
    sample=frame[::max(1,frame.shape[0]//48),::max(1,frame.shape[1]//64)]
    return bool(sample.mean()<5 and np.percentile(sample,98)<12)


class Camera:
    """Independent preview and recognition, with bounded startup fallbacks."""
    def __init__(self, model, index=-1, backend='auto', log=lambda text:None):
        self.model=str(model); self.index=index; self.backend=backend; self.log=log
        self.stop_event=threading.Event();self.lock=threading.Lock()
        self.raw=None;self.preview=None;self.result=None
        self.capture_error='正在打开摄像头…';self.inference_error='正在加载手势识别…'
        self.reader=None;self.worker=None;self.cap=None
        self.actual_backend='';self.actual_index=None;self.last_capture=0
        self.started_at=time.monotonic();self.dark_since=None;self.dark=False
        self.attempts=[];self.frame_count=0;self.result_count=0;self.source_size=None
    @property
    def error(self):
        if self.capture_error:return self.capture_error
        if self.last_capture and time.monotonic()-self.last_capture>3:
            return '摄像头已超过 3 秒没有新画面，请点击「重试摄像头」'
        if self.dark:
            return '收到的画面持续接近全黑：请切换摄像头或模式；也请检查遮挡、光线及桌面应用摄像头权限'
        return self.inference_error
    def start(self):
        self.reader=threading.Thread(target=self.capture,daemon=True,name='camera-capture')
        self.worker=threading.Thread(target=self.infer,daemon=True,name='hand-recognition')
        self.reader.start();self.worker.start()
    def candidates(self, cv2):
        if sys.platform!='win32':return [(max(0,self.index),'系统默认',cv2.CAP_ANY)]
        choices={'msmf':('Windows标准',cv2.CAP_MSMF),'dshow':('兼容模式',cv2.CAP_DSHOW)}
        backends=[choices[self.backend]] if self.backend in choices else [choices['msmf'],choices['dshow']]
        indices=range(4) if self.index<0 else [self.index]
        return [(i,name,api) for i in indices for name,api in backends]
    def publish(self, cv2, frame):
        stamp=time.monotonic()
        self.source_size=(frame.shape[1],frame.shape[0])
        # Keep camera's native capture format; resize only the software copy.
        # Some drivers return black frames after forcing a width/FPS combination.
        scale=min(1,640/frame.shape[1],480/frame.shape[0])
        if scale<1:frame=cv2.resize(frame,(round(frame.shape[1]*scale),round(frame.shape[0]*scale)),interpolation=cv2.INTER_AREA)
        rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
        is_dark=frame_is_dark(frame)
        self.dark_since=(self.dark_since if self.dark_since is not None else stamp) if is_dark else None
        self.dark=self.dark_since is not None and stamp-self.dark_since>=1.5
        self.frame_count+=1;self.last_capture=stamp
        with self.lock:
            self.preview=(self.frame_count,stamp,rgb)
            # A black frame must not drive any finger; recognition of earlier
            # frames will expire through Motion's existing freshness checks.
            self.raw=None if is_dark else (self.frame_count,stamp,frame)
        return is_dark
    def open_candidate(self,cv2,candidate):
        index,name,api=candidate
        self.capture_error=f'正在打开摄像头 {index+1} · {name}…'
        self.log(f'CAMERA OPEN index={index} backend={name} native_format=true')
        cap=cv2.VideoCapture(index,api);self.cap=cap
        return cap
    def capture(self):
        cap=None
        try:
            import cv2
            first_dark=None;selected=None;failures=[]
            for candidate in self.candidates(cv2):
                if self.stop_event.is_set():return
                cap=self.open_candidate(cv2,candidate)
                index,name,api=candidate
                self.attempts.append({'index':index,'backend':name,'result':'opening'})
                attempt=self.attempts[-1]
                if not cap.isOpened():
                    attempt['result']='cannot_open';failures.append(f'{index+1}/{name}打不开')
                    cap.release();cap=None;continue
                self.dark_since=None;self.dark=False
                opened=time.monotonic();bad_reads=0;first_frame_at=None
                while not self.stop_event.is_set():
                    ok,frame=cap.read()
                    if not ok or frame is None or not frame.size:
                        bad_reads+=1
                        if bad_reads>=8:break
                        self.stop_event.wait(.08);continue
                    bad_reads=0
                    if first_frame_at is None:first_frame_at=time.monotonic()
                    self.actual_index=index;self.actual_backend=name
                    dark=self.publish(cv2,frame)
                    if not dark:
                        selected=candidate;attempt['result']='ready';break
                    if time.monotonic()-first_frame_at>=2:
                        if first_dark is None:first_dark=candidate
                        attempt['result']='near_black';break
                    self.capture_error=f'摄像头 {index+1} · {name} 画面偏黑，正在检查…'
                if self.stop_event.is_set():return
                if selected:break
                if attempt['result']=='opening':attempt['result']='read_failed'
                failures.append(f'{index+1}/{name}：'+attempt['result'])
                self.log('CAMERA RETRY '+str(attempt))
                cap.release();cap=None
                with self.lock:self.raw=None
            if selected is None and first_dark:
                # Keep a real preview and explain darkness if no better input
                # exists. Do not loop forever or call a dark image successful.
                cap=self.open_candidate(cv2,first_dark)
                if cap.isOpened():selected=first_dark
            if selected is None:
                raise RuntimeError('摄像头打不开：请先关闭系统「相机」和其他视频应用，点击重试；也可切换摄像头或检查桌面应用摄像头权限。')
            self.actual_index,self.actual_backend,_=selected;self.capture_error=''
            self.log(f'CAMERA CAPTURING index={self.actual_index} backend={self.actual_backend} size={self.source_size}')
            failures_in_row=0
            while not self.stop_event.is_set():
                ok,frame=cap.read()
                if not ok or frame is None or not frame.size:
                    failures_in_row+=1
                    if failures_in_row>=8:raise RuntimeError('画面中断，请点击「重试摄像头」')
                    self.stop_event.wait(.03);continue
                failures_in_row=0;self.publish(cv2,frame)
        except Exception as exc:
            self.capture_error=str(exc);self.log('CAMERA FAILED '+traceback.format_exc())
        finally:
            if cap is not None:cap.release()
            self.cap=None
    def infer(self):
        try:
            import cv2, mediapipe as mp
            name=Path(self.model).name
            self.log(f'VISION loading mediapipe={mp.__version__} model={name}')
            base=mp.tasks.BaseOptions(model_asset_buffer=Path(self.model).read_bytes(),
                                      delegate=mp.tasks.BaseOptions.Delegate.CPU)
            if 'gesture_recognizer' in name:
                kind='gesture'
                detector=mp.tasks.vision.GestureRecognizer.create_from_options(
                    mp.tasks.vision.GestureRecognizerOptions(
                        base_options=base,running_mode=mp.tasks.vision.RunningMode.VIDEO,num_hands=4,
                        min_hand_detection_confidence=.4,min_hand_presence_confidence=.4,
                        min_tracking_confidence=.5))
            elif 'holistic' in name:
                kind='holistic'
                detector=mp.tasks.vision.HolisticLandmarker.create_from_options(
                    mp.tasks.vision.HolisticLandmarkerOptions(
                        base_options=base,running_mode=mp.tasks.vision.RunningMode.VIDEO))
            else:
                kind='hand'
                detector=mp.tasks.vision.HandLandmarker.create_from_options(
                    mp.tasks.vision.HandLandmarkerOptions(
                        base_options=base,running_mode=mp.tasks.vision.RunningMode.VIDEO,num_hands=4,
                        min_hand_detection_confidence=.4,min_hand_presence_confidence=.4,
                        min_tracking_confidence=.5))
            with detector:
                self.inference_error='';self.log(f'VISION READY CPU mode={kind}')
                seen=-1;last_ms=-1
                while not self.stop_event.is_set():
                    with self.lock:raw=self.raw
                    if raw is None or raw[0]==seen:
                        self.stop_event.wait(.003);continue
                    seq,stamp,frame=raw;seen=seq
                    rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                    image=mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb)
                    ms=max(last_ms+1,int(stamp*1000));last_ms=ms
                    aspect=frame.shape[1]/frame.shape[0]
                    if kind=='gesture':
                        result=detector.recognize_for_video(image,ms)
                    else:
                        result=detector.detect_for_video(image,ms)
                    if kind=='holistic':
                        hands=[]
                        for pts,side in ((result.left_hand_landmarks,'Left'),
                                         (result.right_hand_landmarks,'Right')):
                            if pts:hands.append(hand([(p.x,p.y) for p in pts],side,stamp,aspect))
                    else:
                        hands=[hand([(p.x,p.y) for p in pts],side[0].category_name,stamp,aspect)
                               for pts,side in zip(result.hand_landmarks,result.handedness)]
                    with self.lock:self.result=(seq,stamp,rgb,hands)
                    self.result_count+=1
        except Exception as exc:
            self.inference_error='识别启动失败：'+str(exc)
            self.log('VISION FAILED '+traceback.format_exc())
    def latest(self):
        with self.lock:return self.result
    def latest_preview(self):
        with self.lock:return self.preview
    def diagnostics(self):
        return dict(requested_index=self.index,requested_backend=self.backend,
                    actual_index=self.actual_index,actual_backend=self.actual_backend,
                    source_size=self.source_size,capture_frames=self.frame_count,recognition_frames=self.result_count,
                    capture_error=self.capture_error,inference_error=self.inference_error,
                    near_black=self.dark,attempts=self.attempts)
    def close(self, wait=0):
        self.stop_event.set()
        deadline=time.monotonic()+wait
        for thread in (self.reader,self.worker):
            if thread and thread.is_alive() and wait>0:thread.join(max(0,deadline-time.monotonic()))
        return not any(t and t.is_alive() for t in (self.reader,self.worker))
