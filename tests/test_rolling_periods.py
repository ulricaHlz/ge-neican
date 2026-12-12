import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from pipeline.rolling_periods import build_reports
from pipeline.digest_feed import build_topic_feed
import xml.etree.ElementTree as ET

class RollingPeriodsTests(unittest.TestCase):
    def make_data(self, root):
        (root/'period-seeds').mkdir()
        (root/'index.json').write_text(json.dumps(['2026-12-01','2026-12-12']))
        old=dict(event_id='same',title='Old',time='2026-12-01',published_at='2026-12-01T01:00:00Z',facts=['old'],sources=[])
        new={**old,'title':'New','facts':['verified revision'],'updates':[dict(kind='substantive_update',at='2026-12-12T01:00:00Z')]}
        other=dict(event_id='unrelated',title='Separate',time='2026-12-12',facts=['separate'],sources=[])
        hidden={**other,'event_id':'hidden','display_level':'C'}
        for day,rows in [('2026-12-01',[old]),('2026-12-12',[new,other,hidden])]:
            (root/(day+'.json')).write_text(json.dumps(dict(items=rows)))
        for days in (7,30,365):
            seed=dict(mode='reviewed',from_date='unused',items=[dict(event_id='stable-topic',title='Topic',time='2026-12-01',facts=['Background'],evidence_event_ids=['same'])])
            (root/'period-seeds'/f'{days}.json').write_text(json.dumps(seed))
        return new

    def test_windows_use_current_public_revision_and_keep_topic_identity(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);self.make_data(root)
            reports=build_reports(root,datetime(2026,12,12,4,tzinfo=timezone.utc))
            for days,start in [(7,'2026-12-06'),(30,'2026-11-13'),(365,'2025-12-13')]:
                report=reports[days]
                self.assertEqual((report['from'],report['to']),(start,'2026-12-12'))
                self.assertEqual(len(report['items']),2)
                topic=next(x for x in report['items'] if x['event_id']=='stable-topic')
                self.assertEqual(topic['current_status'],'New')
                self.assertIn('verified revision',json.dumps(topic))
                self.assertIn('same',topic['supporting_event_ids']+topic['background_event_ids'])
                xml=ET.fromstring(build_topic_feed(report,'weekly'))
                self.assertEqual(len(xml.findall('channel/item')),2)
                self.assertIn('ge-neican:topic:weekly:stable-topic',[x.text for x in xml.findall('channel/item/guid')])

    def test_old_topics_expire_but_background_is_retained_when_event_updates(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);self.make_data(root)
            r=build_reports(root,datetime(2026,12,20,tzinfo=timezone.utc))
            self.assertEqual(r[7]['items'],[])
            self.assertEqual(len(r[30]['items']),2)

    def test_no_timestamp_or_guid_churn_on_identical_rebuild(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);self.make_data(root)
            self.assertEqual(build_reports(root,datetime(2026,12,12,4,tzinfo=timezone.utc)),
                             build_reports(root,datetime(2026,12,12,6,tzinfo=timezone.utc)))

    def test_aliases_merge_revisions_without_losing_unrelated_events(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);new=self.make_data(root)
            report=json.loads((root/'2026-12-12.json').read_text())
            report['items'].append({**new,'event_id':'old-duplicate'})
            (root/'2026-12-12.json').write_text(json.dumps(report))
            (root/'event-aliases.json').write_text('{"old-duplicate":"same"}')
            result=build_reports(root,datetime(2026,12,12,4,tzinfo=timezone.utc))[7]
            self.assertEqual(len(result['items']),2)
            topic=next(x for x in result['items'] if x['event_id']=='stable-topic')
            self.assertNotIn('old-duplicate',json.dumps(topic))
