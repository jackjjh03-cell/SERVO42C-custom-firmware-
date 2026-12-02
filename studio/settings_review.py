"""Track verified controller settings separately from draft editor values."""
from . import profiles

class SettingsReview:
    def __init__(self):
        self.clear()
    def clear(self):
        self.current={}
        self.previous={}
    def observe(self,name,values):
        values=profiles.validate_group(name,values)
        old=self.current.get(name)
        if old is not None and old!=values:self.previous[name]=old
        self.current[name]=values
    def changes(self,name,labels,draft):
        old=self.previous.get(name)
        live=self.current.get(name)
        rows=[]
        for i,label in enumerate(labels):
            try:value=int(draft[i])
            except (ValueError,TypeError):value=None
            rows.append((label,old[i] if old else None,live[i] if live else None,value))
        return rows
    def summary(self,name,draft):
        if name not in self.current:return "Controller settings not read yet"
        try:values=profiles.validate_group(name,tuple(int(v) for v in draft))
        except (ValueError,TypeError):return "Incomplete or invalid editor values"
        count=sum(a!=b for a,b in zip(values,self.current[name]))
        return "{} unapplied change{}".format(count,"" if count==1 else "s") if count else "Matches last controller readback"
