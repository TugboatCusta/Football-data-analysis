// Names and wording for the playing styles saved by src/players/Build_archetypes.py; the rules are in archetypes.py there.
export const STYLES = {
  ball_playing_keeper: ["Ball-Playing Keeper", "Starts attacks with short, accurate passes instead of kicking long."],
  stopper: ["Stopper", "Goes looking for the duel: tackles, headers and strong challenges."],
  ball_playing_defender: ["Ball-Playing Defender", "Sees a lot of the ball at the back and rarely gives it away."],
  no_nonsense_full_back: ["No-Nonsense Full-Back", "Defends first. Tackles and clears, and leaves the attacking to others."],
  inverted_full_back: ["Inverted Full-Back", "Moves inside to help the midfield instead of staying out wide."],
  wing_back: ["Wing-Back", "Gets high up the wing and sends in crosses."],
  ball_winning_midfielder: ["Ball-Winning Midfielder", "Breaks up attacks and wins the ball back for his team."],
  box_to_box_midfielder: ["Box-to-Box Midfielder", "Defends near his own box and turns up in the other one."],
  deep_lying_playmaker: ["Deep-Lying Playmaker", "Runs the game with his passing, short and long."],
  winger: ["Winger", "Stays wide, takes defenders on and crosses."],
  inside_forward: ["Inside Forward", "Comes in from the wing to shoot and get into the box."],
  wide_playmaker: ["Wide Playmaker", "Sets up chances from the wing and sees a lot of the ball."],
  advanced_playmaker: ["Advanced Playmaker", "Creates chances for others from behind the striker."],
  shadow_striker: ["Shadow Striker", "Arrives in the box and shoots, more scorer than passer."],
  ball_carrier: ["Ball Carrier", "Takes defenders on with the ball and often drifts out wide."],
  supporting_forward: ["Supporting Forward", "A striker who drops off to pass and set up chances."],
  breaking_forward: ["Breaking Forward", "Runs in behind and shoots with few touches."],
  target_forward: ["Target Forward", "Gives his team someone to aim at. Contests a lot of high balls."],
};

// the stats behind the styles: label, unit and decimals. * means adjusted for how long the opponent had the ball
export const STATS = {
  long_share: ["Passes that go long", "%", 0], accuracy: ["Pass accuracy", "%", 0],
  pass_share: ["Share of his team’s passes", "%", 1], long_won: ["Accurate long balls per 90", "", 1],
  key_passes: ["Key passes per 90", "", 1], crosses: ["Crosses per 90", "", 1],
  dribbles: ["Dribbles tried per 90", "", 1], shots: ["Shots per 90", "", 1],
  shots_per_touch: ["Shots per 100 touches", "", 1], offsides: ["Offsides per 90", "", 2],
  aerials: ["Aerial duels per 90", "", 1], fouls: ["Fouls per 90", "", 1],
  tackles: ["Tackles per 90*", "", 1], tackles_int: ["Tackles and interceptions per 90*", "", 1],
  clearances: ["Clearances and blocks per 90*", "", 1],
  inside: ["Midfield touches in central areas", "%", 0], wide: ["Attacking touches out wide", "%", 0],
  high_wide: ["Touches high on the wing per 90", "", 1], box: ["Touches in the opposition box per 90", "", 1],
  own_end: ["Touches near his own goal per 90", "", 1], far_end: ["Touches near the opponent’s goal per 90", "", 1],
};
export const adjusted = stat => STATS[stat][0].endsWith("*");
export const figure = (stat, value) => value.toFixed(STATS[stat][2]) + STATS[stat][1];

// wingers and number 10s are judged apart here, unlike in the percentile bars
export const STYLE_GROUPS = { GK: "goalkeeper", CB: "centre-back", FB: "full-back", CM: "central midfielder", W: "winger", CAM: "number 10", ST: "striker" };

const count = n => `${n} match${n === 1 ? "" : "es"}`;

// the panel's heading and sentence for one season; p is the /player response, s the /player/season one
export function headline(p, s) {
  const { status, tag, minutes, style_group: group } = s.style;
  if (status === "tagged") return STYLES[tag];
  if (status === "all_round") return group === "GK"
    ? ["No clear style", "His passing is close to average for a goalkeeper. It’s the only part of a keeper’s style this data can judge."]
    : ["All-Round", `His numbers don’t lean clearly towards one style for a ${STYLE_GROUPS[group]}.`];
  if (status === "no_data") return ["Not available", `Some of the stats a style needs weren’t recorded in ${s.season}.`];
  if (status === "early") return ["Too early to say", `A style needs about 900 recent Premier League minutes. He has ${minutes} this season, and only the two seasons before it count, for less.`];
  if (!s.current) return ["Too few minutes", `He played ${count(s.summary.appearances)} and ${s.summary.minutes} minutes in ${s.season}, too little to judge his style.`];
  return ["Too early to say", `He hasn’t played enough this season.${p.style && !p.style.current ? ` The tag under his name is from ${p.style.season}.` : ""}`];
}

export function wingLine(foot, wing) {
  if (!wing) return null;
  const side = wing === "both" ? "plays on both wings" : `plays mainly on the ${wing}`;
  const footed = { left: "Left-footed", right: "Right-footed", both: "Two-footed" }[foot];
  return footed ? `${footed}, ${side}.` : `${side[0].toUpperCase()}${side.slice(1)}.`;
}

// what the style is based on; empty when there's no style to explain
export function basis(s) {
  const { status, matches, reasons, this_season_only: only, style_group: group } = s.style;
  if (status !== "tagged" && status !== "all_round") return "";
  const when = s.current ? "this season" : `in ${s.season}`;
  return [
    reasons.length ? `Figures are from ${count(matches)} ${when}, next to the average ${STYLE_GROUPS[group]}.` : `Judged on ${count(matches)} ${when}.`,
    only ? `His style is based on ${s.current ? "this" : "that"} season only.` : "His style also counts earlier seasons.",
    "It describes how he plays, not how well.",
    reasons.some(r => adjusted(r.stat)) ? "*Adjusted for how long the opponent had the ball." : "",
  ].filter(Boolean).join(" ");
}

// the last line of the tag's pop-up
export function tagBasis({ season, matches, current, this_season_only: only }) {
  if (!current) return `From ${season}, the last season he played enough to judge.`;
  return `Based on ${count(matches)} this season${only ? " only" : " and on earlier seasons"}.`;
}
