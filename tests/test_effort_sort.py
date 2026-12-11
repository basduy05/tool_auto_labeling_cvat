"""Queue effort ordering uses absolute correction totals, independently of the old CLC risk proxy."""
from autocvat.services import ace_review as AR


def test_queue_total_effort_sort_descending_stable_and_unknown_last():
    def row(i, total, proxy, *, stale=False, status='available'):
        return {'image_id':i,'effort_score':proxy,'stale':stale,
                'effort_label':{'status':status,'total_edit_units':total,'level':'low'}}
    rows=[row('four',4,99),row('eight-b',8,0),row('zero',0,100),row('missing',None,200,status='unavailable'),
          row('eight-a',8,1),row('partial',500,300,status='unavailable'),row('stale',999,400,stale=True)]
    original=list(rows)
    ordered=sorted(rows,key=AR._sort_key('total_effort'))
    assert [r['image_id'] for r in ordered]==['eight-a','eight-b','four','zero','missing','partial','stale']
    assert rows==original
