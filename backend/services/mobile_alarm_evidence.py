"""Safe, event-bound evidence manifests for the employee alarm detail page.

No frame is acquired here. A notification can be sent before its frozen
evidence is written; subsequent reads expose only files belonging to that alarm.
"""
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import quote


IMAGE_TYPES={'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp'}


def json_value(value,kind):
    if isinstance(value,kind):return value
    try:
        parsed=json.loads(value or ('{}' if kind is dict else '[]'))
        return parsed if isinstance(parsed,kind) else kind()
    except (ValueError,TypeError):return kind()


def evidence_path(root,reference,*,image=False):
    if not isinstance(reference,str) or not reference or '://' in reference or reference.lower().startswith('data:'):
        return None
    relative=Path(reference)
    if relative.is_absolute():return None
    try:
        path=(Path(root)/relative).resolve()
        if not path.is_relative_to((Path(root)/'logs/alarms').resolve()):return None
        if image and path.suffix.lower() not in IMAGE_TYPES:return None
        return path if path.is_file() else None
    except (OSError,ValueError):return None


def safe_scalar(value):
    # Diagnostic metadata should never return arbitrary objects or file paths.
    if value is None or isinstance(value,(bool,int)):return value
    if isinstance(value,float):return value if math.isfinite(value) else None
    return value[:100] if isinstance(value,str) else None


def mobile_evidence(row,root):
    extra=json_value(row.get('extra_data'),dict)
    capture=extra.get('snapshot_capture') if isinstance(extra.get('snapshot_capture'),dict) else {}
    sample=extra.get('event_sample') if isinstance(extra.get('event_sample'),dict) else {}
    post=extra.get('post_processing') if isinstance(extra.get('post_processing'),dict) else {}
    video=extra.get('event_video') if isinstance(extra.get('event_video'),dict) else {}
    frames={item['path']:item for item in extra.get('evidence_frames',[]) if isinstance(item,dict) and isinstance(item.get('path'),str)} if isinstance(extra.get('evidence_frames'),list) else {}
    items=[]
    references=json_value(row.get('images'),list)
    for index,reference in enumerate(references):
        path=evidence_path(root,reference,image=True)
        context=frames.get(reference) if isinstance(reference,str) else None
        primary=index==0 and capture.get('success') is True and not context
        source=capture.get('source') or sample.get('source')
        frozen=source in {'decision_frame_at_trigger','trigger_buffer','frame_frozen_at_trigger'} or (
            source!='latest_frame_fallback' and capture.get('paired') is True and capture.get('frame_id') is not None)
        is_trigger=primary and frozen
        frame_capture=(context or {}).get('captured_at') if context else (capture.get('captured_at') or sample.get('captured_at')) if primary else None
        paired=is_trigger and capture.get('paired') is True
        revision=''
        if path:
            try:
                stat=path.stat()
                revision=hashlib.sha256(f'{reference}:{stat.st_mtime_ns}:{stat.st_size}:{frame_capture}'.encode()).hexdigest()[:20]
            except OSError:path=None
        base='/api/access/alarms/'+quote(str(row['id']),safe='')+'/images/'+str(index)
        item=dict(index=index,available=bool(path),kind='context' if context else 'trigger' if is_trigger else 'unverified',
            captured_at=safe_scalar(frame_capture),paired=paired,
            frame_id=safe_scalar(capture.get('frame_id')) if is_trigger else None,
            offset_seconds=safe_scalar((context or {}).get('offset_seconds')),
            revision=revision,url=base+'?v='+revision if path else None)
        items.append(item)
    available=sum(item['available'] for item in items)
    simulated=bool(row.get('is_simulation'))
    pending=post.get('status') in {'queued','processing'} or (not capture and 'event_sample' in extra and post.get('status') not in {'completed','failed'})
    if available:status='ready' if available==len(items) else 'partial'
    elif simulated:status='simulation'
    elif references:status='missing'
    elif pending:status='pending'
    elif capture.get('success') is False or post.get('status')=='failed':status='failed'
    else:status='unavailable'
    raw_reason=str(capture.get('reason') or post.get('error') or '').split(':',1)[0]
    reason=raw_reason if raw_reason in {
        'monitor_not_running','frozen_trigger_frame_unavailable','frozen_snapshot_save_failed',
        'latest_frame_unavailable','post_processing_queue_full','snapshot_save_failed',
    } else ''
    safe_capture={key:safe_scalar(capture.get(key)) for key in ('success','paired','captured_at','frame_id','saved_at','source','annotated','annotation_alignment')}
    safe_video={key:safe_scalar(video.get(key)) for key in ('success','status','frame_count','fps','duration_seconds')}
    return dict(status=status,reason=reason,image_count=len(items),available_count=available,images=items,
        capture=safe_capture,video=safe_video,event_at=row.get('occurred_at'),
        retry_after_seconds=3 if status=='pending' else 10)
