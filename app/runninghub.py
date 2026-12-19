"""RunningHub short video generation for the live VJ console."""
import json
import os
import threading
import time
import urllib.request
from pathlib import Path

from PySide6 import QtCore

API_ROOT = 'https://www.runninghub.cn'
APP_ID = '2102313145594376193'


class Signals(QtCore.QObject):
    status = QtCore.Signal(str)
    video_ready = QtCore.Signal(str)


class RunningHub:
    def __init__(self, output_dir, signals):
        self.output_dir = Path(output_dir)
        self.signals = signals
        self._busy = False

    def generate(self, prompt):
        if self._busy:
            self.signals.status.emit('已有生成任务正在运行')
            return
        key = os.environ.get('RUNNINGHUB_API_KEY', '').strip()
        if not key:
            self.signals.status.emit('请先设置 RUNNINGHUB_API_KEY 环境变量并重启软件')
            return
        self._busy = True
        threading.Thread(target=self._run, args=(key, prompt), daemon=True).start()

    @staticmethod
    def _request(url, key, data):
        req = urllib.request.Request(url, data=json.dumps(data).encode('utf-8'),
              headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
              method='POST')
        with urllib.request.urlopen(req, timeout=45) as response:
            return json.loads(response.read().decode('utf-8'))

    def _run(self, key, prompt):
        try:
            self.signals.status.emit('正在提交 RunningHub 任务…')
            body = {'nodeInfoList': [
                {'nodeId':'1','fieldName':'prompt','fieldValue':prompt,'description':'提示词'},
                {'nodeId':'1','fieldName':'aspectRatio','fieldData':'[["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"], {"default": "16:9"}]','fieldValue':'16:9','description':'宽高比'},
                {'nodeId':'1','fieldName':'resolution','fieldData':'[["480p", "768p"], {"default": "768p"}]','fieldValue':'768p','description':'分辨率'},
                {'nodeId':'1','fieldName':'duration','fieldData':'[["5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"], {"default": "5"}]','fieldValue':'5','description':'时长（秒）'}],
                'instanceType':'default','usePersonalQueue':'false'}
            result = self._request(f'{API_ROOT}/openapi/v2/run/ai-app/{APP_ID}', key, body)
            task_id = result.get('taskId')
            if not task_id:
                raise RuntimeError(result.get('errorMessage') or str(result))
            self.signals.status.emit(f'任务已提交 · {task_id} · 等待生成…')
            for _ in range(180):
                time.sleep(3)
                result = self._request(f'{API_ROOT}/openapi/v2/query', key, {'taskId': task_id})
                status = str(result.get('status', '')).upper()
                if status in ('FAILED', 'ERROR', 'CANCELLED'):
                    raise RuntimeError(result.get('errorMessage') or f'任务{status}')
                if status == 'SUCCESS':
                    urls = [x.get('url') for x in result.get('results') or [] if x.get('url')]
                    if not urls:
                        raise RuntimeError('任务成功，但没有返回视频地址')
                    self.output_dir.mkdir(parents=True, exist_ok=True)
                    dest = self.output_dir / f'rh_vj_{task_id}.mp4'
                    self.signals.status.emit('生成完成 · 正在下载视频…')
                    urllib.request.urlretrieve(urls[0], dest)
                    self.signals.video_ready.emit(str(dest))
                    self.signals.status.emit('VJ 视频已就绪')
                    return
            raise TimeoutError('等待超时；可在 RunningHub 任务页查看进度')
        except Exception as exc:
            self.signals.status.emit(f'RunningHub 错误：{exc}')
        finally:
            self._busy = False
