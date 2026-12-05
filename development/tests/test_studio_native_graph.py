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
    def test_reversed_direction(self):
        history=[row(0,98304,error=16384,speed=65536,target=131072)]
        _,series,_=graph.window(history,10,"Position","Degrees",origin=65536,direction=-1)
        self.assertEqual(series[0][2],[-180]);self.assertEqual(series[1][2],[-360])
        _,series,_=graph.window(history,10,"Speed",direction=-1)
        self.assertEqual(series[0][2],[-60])
    def test_open_feedback_and_missing_values(self):
        history=[row(0,a=4,b=5,demand=2),row(1,a=None,b=7,demand=0)]
        _,series,_=graph.window(history,10,"Position")
        self.assertEqual(series,[])
        rows,series,_=graph.window(history,10,"Current feedback")
        self.assertEqual(series[0][2],[4,None])
        self.assertEqual(series[1][2],[5,7])
        self.assertEqual(graph.segments(rows,series[0][2]),[[(0,4)]])
    def test_current_feedback_breaks_on_invalid_adc_readbacks(self):
        history=[row(0,a=0,b=1),row(1,a=-1,b=4096),row(2,a=4095,b=2)]
        rows,series,_=graph.window(history,10,"Current feedback")
        self.assertEqual(series[0][2],[0,None,4095])
        self.assertEqual(series[1][2],[1,None,2])
        self.assertEqual(graph.segments(rows,series[0][2]),[[(0,0)],[(2,4095)]])
    def test_gaps_and_window(self):
        history=[row(0,1),row(1,2),row(2),row(3,4),row(12,5)]
        rows,series,_=graph.window(history,20,"Position")
        self.assertEqual(graph.segments(rows,series[0][2]),[[(0,1),(1,2)],[(3,4)],[(12,5)]])
        rows,_,_=graph.window(history,5,"Position")
        self.assertEqual(len(rows),1)
    def test_nonfinite_samples_are_missing_not_spikes(self):
        history=[row(0,1),row(1,float("nan")),row(2,2),row(3,float("inf"))]
        rows,series,_=graph.window(history,10,"Position")
        self.assertEqual(series[0][2],[1,None,2,None])
        self.assertEqual(graph.segments(rows,series[0][2]),[[(0,1)],[(2,2)]])
        self.assertEqual(graph.statistics(series)[0][1:],(2,1,2,1.5,1))
    def test_fast_trace_gaps_and_duplicate_timestamps(self):
        rows=[(0,),(.01,),(.02,),(.03,),(.5,),(.5,),(.51,)]
        self.assertEqual(graph.segments(rows,[1,2,3,4,5,6,7]),
                         [[(0,1),(.01,2),(.02,3),(.03,4)],[(.5,5)],[(.5,6),(.51,7)]])
    def test_axis_labels_resolve_small_changes_at_large_position(self):
        labels=graph.axis_labels(1000000.001,1000000.005,4)
        self.assertEqual(len(set(labels)),5)
        # Binary floating point may choose one extra decimal place. Test
        # the displayed numerical value and resolution, not that formatting.
        for i,label in enumerate(labels):
            self.assertAlmostEqual(float(label.replace(",","")),1000000.005-i*.001,places=6)
    def test_renderer_uses_compatible_tcl_font_measurement(self):
        # Exercise the populated graph path, not just series conversion.
        # This works without a display and rejects newer Tk-only APIs.
        from unittest.mock import Mock, patch
        canvas=Mock()
        canvas.winfo_width.return_value=600
        canvas.winfo_height.return_value=250
        canvas.tk.call.side_effect=lambda command,subcommand,font,value:len(value)*8
        canvas.bbox.return_value=(0,0,60,14)
        rows,series,label=graph.window([row(0,0),row(1,100)],10,"Position","Degrees")
        with patch("tkinter.font.nametofont",side_effect=TypeError("Python 3.8 font API")):
            graph.draw(canvas,rows,series,label,10)
        self.assertIsNotNone(canvas.trace_view)
        self.assertTrue(canvas.tk.call.called)
        self.assertTrue(canvas.create_line.called)
    def test_minimum_span_and_fixed_limits(self):
        lo,hi=graph.axis_limits([-.00058,-.00066],"Position (rev)","Minimum span",".01")
        self.assertAlmostEqual(hi-lo,.01)
        self.assertLess(lo,-.00066);self.assertGreater(hi,-.00058)
        lo,hi=graph.axis_limits([0,100],"Position (deg)","Minimum span","1")
        self.assertLess(lo,0);self.assertGreater(hi,100)
        self.assertEqual(graph.axis_limits([2043,2066],"Current feedback","Manual range",lower="2000",upper="2100"),(2000,2100))
        for lo,hi in (("1","0"),("nan","1"),("0","inf"),("","1")):
            with self.assertRaises(ValueError):graph.axis_limits([0,1],"Position","Manual range",lower=lo,upper=hi)
        with self.assertRaises(ValueError):graph.axis_limits([0,1],"Position","Minimum span","0")
    def test_manual_scale_clips_without_replacing_samples(self):
        trace=[(0,-2),(1,2),(2,3),(3,0)]
        segments=graph.clipped_segments(trace,-1,1)
        self.assertEqual(len(segments),2)
        self.assertEqual(segments[0],[(.25,-1),(.75,1)])
        self.assertEqual(segments[1][-1],(3,0))
        self.assertEqual(trace,[(0,-2),(1,2),(2,3),(3,0)])
        self.assertEqual(graph.clipped_segments([(0,5),(1,5)],-1,1),[])
    def test_dense_draw_preserves_peaks_and_time_order(self):
        segment=[(i/1000.,0.) for i in range(5000)]
        segment[123]=(segment[123][0],100.)
        segment[124]=(segment[124][0],-100.)
        result=graph.pixel_envelope(segment,0,5,100)
        self.assertLessEqual(len(result),400)
        self.assertEqual(result[0],segment[0]);self.assertEqual(result[-1],segment[-1])
        self.assertIn(segment[123],result);self.assertIn(segment[124],result)
        self.assertEqual(result,sorted(result))
        self.assertEqual(len(segment),5000)
    def test_dense_draw_keeps_gaps_separate_and_cursor_samples_intact(self):
        from unittest.mock import Mock
        canvas=Mock();canvas.winfo_width.return_value=400;canvas.winfo_height.return_value=200
        canvas.tk.call.return_value=20;canvas.bbox.return_value=(0,0,60,14)
        history=[row(i/1000.,None if i==2500 else i%30) for i in range(5000)]
        rows,series,label=graph.window(history,5,"Position")
        self.assertEqual(len(graph.segments(rows,series[0][2])),2)
        graph.draw(canvas,rows,series,label,5)
        self.assertEqual(canvas.trace_view[0],rows)
        self.assertEqual(graph.statistics(series)[0][1],4999)
        self.assertEqual(graph.nearest_sample(rows,2.499),2499)
    def test_antialiased_strokes_keep_peak_and_gap(self):
        from studio.plot_lines import _segments, _stroke
        width,height=24,18
        pitch=width+1
        pixels=bytearray(pitch*height)
        for line in ((2,14,8,3,14,14),(19,14,22,11)):
            for segment in _segments(line,()):
                _stroke(pixels,width,height,segment,2)
        def alpha(x,y):
            return pixels[y*pitch+1+x]
        self.assertEqual(alpha(8,3),255)
        self.assertTrue(any(0<alpha(x,y)<255 for x in range(width) for y in range(height)))
        self.assertTrue(all(alpha(x,y)==0 for x in range(16,19) for y in range(height)))
        self.assertEqual(list(_segments((0,0,4,0,12,0),(5,3))),
                         [(0,0,4,0),(4,0,5,0),(8,0,12,0)])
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
