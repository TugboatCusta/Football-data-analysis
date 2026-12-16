// all times show in the visitor's own time zone (the browser's setting)
export const kickTime=iso=>iso ? new Date(iso).toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit",hourCycle:"h23"}) : "TBC";
export const longDay=iso=>iso ? new Date(iso).toLocaleDateString("en-GB",{weekday:"long",day:"numeric",month:"long"}) : "Date to be confirmed";
export const shortDay=iso=>iso ? new Date(iso).toLocaleDateString("en-GB",{day:"numeric",month:"short"}) : "TBC";
// local YYYY-MM-DD, used to group matches by day
export const dayKey=d=>d ? new Date(d).toLocaleDateString("en-CA") : "undated";
export const tzLabel=new Intl.DateTimeFormat("en-GB",{timeZoneName:"short"}).formatToParts(new Date()).find(p=>p.type==="timeZoneName").value;

// "2026-06-03" -> "Jun 2026", "2026-06-03" -> "3 Jun" (dates without a time, as the API sends them; read as UTC so they never shift a day)
const MY=new Intl.DateTimeFormat("en-GB",{month:"short",year:"numeric",timeZone:"UTC"});
const DM=new Intl.DateTimeFormat("en-GB",{day:"numeric",month:"short",timeZone:"UTC"});
export const monthYear=d=>MY.format(new Date(d.slice(0,10)+"T00:00:00Z"));
export const dayMonth=d=>DM.format(new Date(d.slice(0,10)+"T00:00:00Z"));
// "2026-10-16" -> "16 Oct 2026"
const DMY=new Intl.DateTimeFormat("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
export const dayMonthYear=d=>DMY.format(new Date(d.slice(0,10)+"T00:00:00Z"));
