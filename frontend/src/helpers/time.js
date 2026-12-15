// all times show in the visitor's own time zone (the browser's setting)
export const kickTime=iso=>new Date(iso).toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
export const longDay=iso=>new Date(iso).toLocaleDateString("en-GB",{weekday:"long",day:"numeric",month:"long"});
export const shortDay=iso=>new Date(iso).toLocaleDateString("en-GB",{day:"numeric",month:"short"});
// local YYYY-MM-DD, used to group matches by day
export const dayKey=d=>new Date(d).toLocaleDateString("en-CA");
export const tzLabel=new Intl.DateTimeFormat("en-GB",{timeZoneName:"short"}).formatToParts(new Date()).find(p=>p.type==="timeZoneName").value;

export const reducedMotion=()=>matchMedia("(prefers-reduced-motion: reduce)").matches;
