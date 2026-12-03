import pathlib,tempfile,unittest
from threading import Event
from studio import r02_mode_profiles as m
from tools.factory_core.factory_studio import FIELDS,configuration_values

class Fake:
    def __init__(self):
        self.data=[0]*len(FIELDS)
        for i,v in {0:1,3:16,4:1200,7:1,8:1,13:1080,21:1638,22:1,23:1638}.items():self.data[i]=v
        self.calls=[]
    def disabled(self):self.calls.append("disabled")
    def report(self):return list(self.data)
    def query(self,i):return self.data[i]
    def select_mode(self,mode):self.calls.append(("mode",mode));self.data[0]=mode
    def write_setting(self,key,val):
        from tools.factory_core.factory_studio import SETTINGS
        self.calls.append(("setting",key,val))
        self.data[SETTINGS[key][3]]=SETTINGS[key][4](val)
    def write_tuning(self,key,val):
        from tools.factory_core.factory_studio import TUNING
        self.calls.append(("tuning",key,val))
        self.data[TUNING[key][1]]=val
class TestModes(unittest.TestCase):
    def test_individual_profile_export(self):
        values=m.factory_defaults()
        content=m.export_text("FOC",values)
        self.assertEqual(m.parse_export(content,"FOC"),values)
        with self.assertRaises(ValueError):m.parse_export(content,"UART")
        with self.assertRaises(ValueError):m.parse_export("{}", "FOC")
        with self.assertRaises(ValueError):m.parse_export(" "*16385,"FOC")
    def test_progress_reports_actual_changed_fields(self):
        c=Fake();baseline=m.capture(configuration_values(c.data));values=dict(baseline)
        values["Kp raw"]=1900
        seen=[]
        m.apply_mode(c,1,values,baseline,Event(),lambda *args:seen.append(args))
        self.assertEqual(seen[:2],[("Writing Kp raw",0,1),("Verified Kp raw",1,1)])
        self.assertEqual([v for v in c.calls if isinstance(v,tuple)],[("tuning","Kp raw",1900)])
    def test_named_library_roundtrip_and_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            path=pathlib.Path(folder)/"named.json"
            defaults=m.factory_defaults()
            lib=m.load_library(path,{"FOC":defaults})
            self.assertEqual(lib["FOC"],{"Previous profile":defaults})
            self.assertEqual(lib["OPEN"],{"Default":defaults})
            self.assertEqual(lib["UART"],{"Default":defaults})
            lib["FOC"]["Quiet"]=dict(defaults,**{"Kp raw":1200})
            lib["UART"]["Fast"]=defaults
            m.save_library(path,lib)
            self.assertEqual(m.load_library(path),lib)
            with self.assertRaises(ValueError):m.validate_name("quiet",lib["FOC"])
            with self.assertRaises(ValueError):m.validate_name(" ",lib["FOC"])
            lib["OPEN"]["quiet"]=defaults
            m.save_library(path,lib)
            self.assertEqual(m.load_library(path),lib)
    def test_profile_files_protected(self):
        with tempfile.TemporaryDirectory() as folder:
            path=pathlib.Path(folder)/"profiles.json"
            values=m.factory_defaults()
            path.write_text("broken",encoding="utf-8")
            with self.assertRaises(ValueError):m.save(path,{"FOC":values})
            self.assertEqual(path.read_text(),"broken")
            with self.assertRaises(ValueError):m.save_library(path,{mode:{} for mode in m.MODES})
            self.assertEqual(path.read_text(),"broken")
            path.unlink()
            m.save(path,{"FOC":values},expected={})
            with self.assertRaises(ValueError):m.save(path,{"UART":values},expected={})
            self.assertEqual(m.load(path),{"FOC":values})
            c=Fake()
            with self.assertRaises(ValueError):m.switch(c,2,{},Event(),path)
            self.assertEqual(c.data[0],1)
            self.assertFalse(any(isinstance(x,tuple) for x in c.calls))
            path.unlink()
            library={mode:{} for mode in m.MODES}
            m.save_library(path,library)
            newer=m.copy_library(library);newer["UART"]["Fast"]=values
            m.save_library(path,newer,expected=library)
            with self.assertRaises(ValueError):m.save_library(path,library,expected=library)
            self.assertEqual(m.load_library(path),newer)
    def test_factory_defaults(self):
        values=m.factory_defaults()
        self.assertEqual(values,{"Current index (0–12)":6,"Kp raw":1638,"Ki raw":1,"Kd raw":1638,
                                 "Current-loop gain raw (factory Q11 / ACC)":286,"PWM limit raw":1080})
        values["Kp raw"]=0
        self.assertEqual(m.factory_defaults()["Kp raw"],1638)
    def test_capture_and_restore(self):
        c=Fake();original=m.capture(configuration_values(c.data))
        uart=dict(original);uart["Kp raw"]=2400
        with tempfile.TemporaryDirectory() as folder:
            path=pathlib.Path(folder)/"modes.json"
            p=m.switch(c,2,{"UART":uart},Event(),path)
            self.assertEqual(p["FOC"],original)
            self.assertEqual(m.load(path)["FOC"],original)
            self.assertEqual(c.data[21],2400)
            m.switch(c,1,p,Event(),path)
            self.assertEqual(c.data[21],1638)
            self.assertEqual(p["UART"]["Kp raw"],2400)
            self.assertEqual(c.data[3],16)
            self.assertEqual([call for call in c.calls if isinstance(call,tuple) and call[0] in ("tuning","setting")],[("tuning","Kp raw",2400),("tuning","Kp raw",1638)])
    def test_factory_protection_off_does_not_block_gain_profile(self):
        c=Fake();c.data[7]=0
        original=m.capture(configuration_values(c.data))
        desired=dict(original);desired["Kp raw"]=1900
        with tempfile.TemporaryDirectory() as folder:
            p=m.switch(c,2,{"UART":desired},Event(),pathlib.Path(folder)/"modes.json")
            self.assertEqual(c.data[7],0)
            self.assertEqual(c.data[21],1900)
            self.assertEqual(p["FOC"],original)
    def test_mode_read_is_minimal_and_cancelable(self):
        c=Fake();reads=[];query=c.query;cancel=Event()
        def read(i):
            reads.append(i)
            return query(i)
        c.query=read
        mode,values=m.read_active_mode(c,cancel)
        self.assertEqual(mode,1)
        self.assertEqual(values,m.capture(configuration_values(c.data)))
        self.assertEqual(reads,[0,4,21,22,23,12,13,0])
        reads.clear()
        def interrupted(i):
            value=read(i)
            if len(reads)==3:cancel.set()
            return value
        c.query=interrupted
        with self.assertRaisesRegex(ValueError,"cancelled"):
            m.read_active_mode(c,cancel)
        self.assertEqual(len(reads),3)
        self.assertEqual(c.calls,[])
    def test_cancel_before_mode_write(self):
        c=Fake();cancel=Event();cancel.set()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):m.switch(c,2,{},cancel,pathlib.Path(folder)/"modes.json")
            self.assertEqual(c.data[0],1)
            self.assertEqual(c.calls,[])
    def test_profile_stops_if_mode_changes_between_writes(self):
        c=Fake();original=m.capture(configuration_values(c.data))
        desired=dict(original);desired["Kp raw"]=2000;desired["Ki raw"]=10
        write=c.write_tuning
        def changed(key,val):
            write(key,val);c.data[0]=2
        c.write_tuning=changed
        with self.assertRaisesRegex(ValueError,"mode changed"):
            m.apply_mode(c,1,desired,original,Event())
        self.assertEqual(c.data[22],1)

    def test_profile_stops_if_another_value_changes_between_writes(self):
        c=Fake();original=m.capture(configuration_values(c.data))
        desired=dict(original);desired["Kp raw"]=2000;desired["Ki raw"]=10
        write=c.write_tuning
        def changed(key,val):
            write(key,val);c.data[23]=1234
        c.write_tuning=changed
        with self.assertRaisesRegex(ValueError,"settings changed"):
            m.apply_mode(c,1,desired,original,Event())
        self.assertEqual(c.data[22],1)
        self.assertEqual(c.data[23],1234)
        self.assertEqual([call for call in c.calls if isinstance(call,tuple)],[("tuning","Kp raw",2000)])
