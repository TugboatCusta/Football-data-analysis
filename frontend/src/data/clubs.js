// club code and badge colours (background, text) for clubs in the current season
export const clubs={
  "Arsenal":["ARS","#DB0007","#fff"],"Man City":["MCI","#6CABDD","#08243a"],"Liverpool":["LIV","#C8102E","#fff"],
  "Brighton":["BHA","#0057B8","#fff"],"Leeds":["LEE","#FFCD00","#1d2a5c"],"Brentford":["BRE","#E30613","#fff"],
  "Bournemouth":["BOU","#DA291C","#111"],"Chelsea":["CHE","#034694","#fff"],"Hull":["HUL","#F5A12D","#111"],
  "Tottenham":["TOT","#e9ebf0","#132257"],"Aston Villa":["AVL","#670E36","#9fd4ff"],"Newcastle":["NEW","#f2f2f2","#111"],
  "Everton":["EVE","#003399","#fff"],"Coventry":["COV","#59CBE8","#0b2a3a"],"Nott'm Forest":["NFO","#DD0000","#fff"],
  "Fulham":["FUL","#f2f2f2","#111"],"Ipswich":["IPS","#0044A9","#fff"],"Sunderland":["SUN","#EB172B","#fff"],
  "Man United":["MUN","#DA291C","#ffe500"],"Crystal Palace":["CRY","#1B458F","#ff5a5f"]
};

// clubs from earlier Premier League seasons (they can appear in last season's player values)
export const formerClubs={
  "Burnley":["BUR","#6C1D45","#99D6EA"],"Leicester":["LEI","#003090","#FDBE11"],"Luton":["LUT","#F78F1E","#002D62"],
  "Norwich":["NOR","#00A650","#FFF200"],"Sheffield United":["SHU","#EE2737","#fff"],"Southampton":["SOU","#D71920","#fff"],
  "Watford":["WAT","#FBEE23","#ED2127"],"West Brom":["WBA","#122F67","#fff"],"West Ham":["WHU","#7A263A","#1BB1E7"],
  "Wolves":["WOL","#FDB913","#231F20"]
};

export const allClubs={...clubs,...formerClubs};

// logo files live in public/logos, in premier-league or previous-premier-league, named by club code
const formerCodes=new Set(Object.values(formerClubs).map(([code])=>code));
export const logoUrl=code=>`/logos/${formerCodes.has(code)?"previous-premier-league":"premier-league"}/${code}.png`;
