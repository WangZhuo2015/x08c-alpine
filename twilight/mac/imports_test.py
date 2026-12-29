"""Exercise the actual Mac adapters with isolated, generated metadata."""
import json
import plistlib
from local_camera import Catalog
from local_muse import Reader
from local_music import Library


def validate(tmp):
    data = tmp/'input.json'
    data.write_text(json.dumps([dict(role='assistant',text='段落 '+str(i),token='private') for i in range(60)]))
    reader = Reader(data)
    first = reader.call('muse.history',{})
    assert first['pages']==2 and len(first['rows'])==48 and not first['rows'][0]['speak']
    assert 'private' not in str(first)
    past = reader.call('muse.earlier',{})['snapshot']
    assert len(past['rows'])==12 and not past['earlier']
    assert reader.call('muse.history',dict(page=0,revision=past['revision']))['rows'][-1]['text']=='段落 59'
    data.write_text(json.dumps([dict(name='镜头',online=True,id='private',url='private')]))
    camera = Catalog(data)
    listing = camera.call('camera.list',{})
    assert 'private' not in str(listing)
    key = listing['cameras'][0]['id']
    assert camera.call('camera.pin',dict(id=key))['pinned']==key
    assert not camera.call('camera.source',dict(direct=False))['cameras']
    data.write_bytes(plistlib.dumps({'Tracks':{str(i):{'Name':'曲目 '+str(i),'Artist':'Test','Location':'private'}
                                             for i in range(28)}}))
    library = Library(data)
    first = library.call('music.collection',dict(kind='songs'))
    assert first['more']==24 and 'private' not in str(first)
    last = library.call('music.collection',dict(kind='songs',offset=first['more']))
    assert not last['more'] and len(last['rows'])==4
    result = library.call('music.collection',dict(kind='find',term='曲目 27'))
    assert len(result['rows'])==1 and not result['rows'][0]['available']
    for adapter, op in ((library,'music.browse'), (camera,'camera.play'), (reader,'muse.send')):
        try:
            adapter.call(op,{})
        except ValueError:
            continue
        raise AssertionError(op)
    print('PASS local history, camera catalog, Music XML, private field exclusion and offline operations',flush=True)
