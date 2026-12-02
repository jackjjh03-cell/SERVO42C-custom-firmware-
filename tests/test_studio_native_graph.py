import unittest
from studio import native_graph as graph

def row(t,pos=None,error=None,speed=None,demand=None,a=None,b=None,phase=None,target=None):
    return (t,pos,error,speed,demand,a,b,phase,target)

class NativeGraphTests(unittest.TestCase):
    def test_units_and_target(self):
        rows,series,label=graph.window([row(0,65536,target=131072),row(1,98304,target=131072)],10,"Position","Degrees",origin=65536)
        self.assertEqual(series[0][2],[0,180]);self.assertEqual(series[1][2],[360,360])
        self.assertIn("local zero",label)
        _,series,_=graph.window([row(1,speed=65536)],10,"Speed")
        self.assertEqual(series[0][2],[60])
    def test_open_feedback_and_missing_values(self):
        history=[row(0,a=4,b=5,demand=2),row(1,a=None,b=7,demand=0)]
        _,series,_=graph.window(history,10,"Position")
        self.assertEqual(series,[])
        rows,series,_=graph.window(history,10,"Current feedback")
        self.assertEqual(series[0][2],[4,None])
        self.assertEqual(series[1][2],[5,7])
        self.assertEqual(graph.segments(rows,series[0][2]),[[(0,4)]])
    def test_gaps_and_window(self):
        history=[row(0,1),row(1,2),row(2),row(3,4),row(12,5)]
        rows,series,_=graph.window(history,20,"Position")
        self.assertEqual(graph.segments(rows,series[0][2]),[[(0,1),(1,2)],[(3,4)],[(12,5)]])
        rows,_,_=graph.window(history,5,"Position")
        self.assertEqual(len(rows),1)
    def test_no_invented_load(self):
        self.assertNotIn("Load",graph.VIEWS)
        with self.assertRaises(ValueError):graph.window([row(0)],10,"Load")
        with self.assertRaises(ValueError):graph.window([row(0,1)],10,"Position","Millimeters","")

class GraphInspectionTests(unittest.TestCase):
    def test_statistics_ignore_missing(self):
        series=[("A","#fff",[1,None,3,5]),("B","#000",[None,None,None])]
        self.assertEqual(graph.statistics(series),[("A",3,1,5,3,4)])
    def test_nearest_sample(self):
        rows=[(0,),(1,),(4,)]
        self.assertIsNone(graph.nearest_sample(rows,-1))
        self.assertEqual(graph.nearest_sample(rows,1.1),1)
        self.assertEqual(graph.nearest_sample(rows,3.5),2)
        self.assertIsNone(graph.nearest_sample(rows,5))
