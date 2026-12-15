import os, tempfile
os.environ.setdefault('SEVEN_DAYS_DB', tempfile.mktemp(suffix='.db'))
import unittest
from app.memory import save_expedition, load_expedition, adjust_relationship, get_relationship, delete_expedition

def _t_expedition_roundtrip():
    state={'floor':2,'hp':74,'inventory':[{'name':'Moonstone','qty':1}]}
    save_expedition('tester','session-1',state)
    assert load_expedition('tester') == ('session-1',state)

def _t_relationship_progression():
    adjust_relationship('tester','Mira',affinity=50,trust=50,note='I trust you')
    rel=get_relationship('tester','Mira')
    assert rel['status']=='trusted'
    assert rel['trust']==50

def _t_delete_save():
    delete_expedition('tester')
    assert load_expedition('tester') is None


class SaveTests(unittest.TestCase):
    def test_saves_in_order(self):
        _t_expedition_roundtrip(); _t_relationship_progression(); _t_delete_save()
