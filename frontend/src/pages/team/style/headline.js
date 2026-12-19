// the one-line answer, before any numbers
const LINES = {
  Possession: "like to keep the ball.",
  Direct: "get the ball forward with long passes.",
  Short: "prefer short passes.",
  "Possession Short": "keep the ball with short passes.",
  "Possession Direct": "keep the ball, but also go long.",
  Mixed: "don’t lean strongly towards keeping the ball or going long.",
};
export const headline = (team, tags) => `${team} ${LINES[tags.filter(k => k !== "Crosses").join(" ")]}`;
