import type { Row } from './api';

export function cleaningPhotoUrl(propertyId:string,photo:Row){return `/api/properties/${propertyId}/tasks/${String(photo.task_id)}/cleaning/photos/${String(photo.id)}`}
export function CleaningPhotoGallery({propertyId,photos}:{propertyId:string;photos:Row[]}){
  return <div className="cleaning-photo-gallery">{photos.map(p=><figure key={String(p.id)}><a href={cleaningPhotoUrl(propertyId,p)} target="_blank" rel="noreferrer"><img src={cleaningPhotoUrl(propertyId,p)} loading="lazy" alt={`第${String(p.round_number)}轮检查项照片`}/></a><figcaption>第{String(p.round_number)}轮 · {p.mode==='SELF'?'自检':'抽检'}<br/>{String(p.uploader_name)} · {new Date(String(p.created_at)).toLocaleString('zh-CN')}</figcaption></figure>)}</div>;
}
