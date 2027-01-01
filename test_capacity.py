import unittest
from unittest.mock import patch
from datetime import datetime
import test_hybrid
from smart_reminder import WIB

class Capacity(unittest.TestCase):
    setUp=test_hybrid.Hybrid.setUp
    main_cmd=test_hybrid.Hybrid.main_cmd
    main_request=test_hybrid.Hybrid.main_request
    wa=test_hybrid.Hybrid.wa

    def simulate(self,n):
        now=int(datetime(2032,1,10,9,tzinfo=WIB).timestamp())
        with patch('hybrid_backend.time.time',return_value=now):
            for i in range(n):
                uid=str(2000+i)
                self.main_cmd('/start',mode='personal',uid=int(uid))
                with self.bot.db:
                    self.bot.q("UPDATE users SET wa=? WHERE tg=?",(uid+'@lid',uid))
                payload=dict(op='sync',targets=[uid],mode='personal',smart_names={uid:'Dummy'},
                    snapshot=dict(attendance=[dict(mata_kuliah='PBO',batas='10-01-2032, 12:00 WIB',sudah_hadir=False)],
                    tasks=[dict(id='c'*12,name='Latihan',due=now+86400,submitted=False)]))
                for _ in range(2):
                    self.assertEqual(self.main_request(**payload).json['smart_handled'],[uid])
            count=self.bot.q("SELECT count(*) FROM queue WHERE state='ready'").fetchone()[0]
            self.assertEqual(count,4*n)
            for _ in range(count):
                items=self.wa(op='pull',ready=True,separateTick=True)['items']
                if items:
                    self.wa(op='ack',results=[dict(id=x['id'],attempt=x['attempt'],ok=True) for x in items])
                if not self.bot.q("SELECT 1 FROM queue WHERE state='ready'").fetchone():
                    break
            self.assertEqual(self.bot.q("SELECT count(*) FROM queue WHERE state='sent' AND tries=1").fetchone()[0],count)
            self.assertEqual(self.post.call_count,2*n)
    def test_twenty(self):
        self.simulate(20)
    def test_fifty(self):
        self.simulate(50)
