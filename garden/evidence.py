"""Bounded in-memory Garden history. Captures are new PIL images on each read."""
from collections import deque
import json
import time


class GardenEvidence:
    def __init__(self, folder, debug=False):
        self.folder = folder
        folder.mkdir(parents=True)
        self.debug = debug
        self.recent = deque(maxlen=4)
        self.sequence = 0
        self.last_key = None
        self.source = None

    def observe(self, image, rows, page, source, state=None):
        key = (page,source,state,tuple(sorted(t for t,s,_ in rows if s >= .94)))
        self.source = source
        if key != self.last_key:
            self.sequence += 1
            self.last_key = key
            self.recent.append((self.sequence,image,rows))
            if self.debug:
                self._save(self.recent[-1])
        elif not self.debug:
            # Keep the latest actual image if animation or selection changes no text.
            self.recent[-1] = (self.sequence,image,rows)

    def _save(self, sample):
        number,image,rows = sample
        image.save(self.folder/f'{number:04}.png')
        (self.folder/f'{number:04}.json').write_text(
            json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')

    def action(self, name, point, **details):
        record = dict(sample=self.sequence,action=name,point=point,source=self.source,
                      time=round(time.time(),3),**details)
        with (self.folder/'actions.jsonl').open('a',encoding='utf-8') as log:
            log.write(json.dumps(record,ensure_ascii=False)+'\n')
        if not self.debug and name in ('开始游戏','返回并复查周进度','退出乐园准备页','领取周奖励'):
            self._save(self.recent[-1])

    def save_failure(self):
        for sample in self.recent:
            self._save(sample)
