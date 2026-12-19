import { onLink, teamUrl } from "../../helpers/nav.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import StyleTags from "../../shared-components/StyleTags.jsx";

// tags: show the club's style of play under its name. Only for matches still to come: today's tag may not fit how a
// team played in an old result.
export default function FixtureTeam({ team, home = false, tags = false }) {
  const link = (
    <a className="team" href={teamUrl(team)} onClick={onLink}>
      {!home && <ClubBadge team={team} />}
      <span className="name">{team}</span>
      {home && <ClubBadge team={team} />}
    </a>
  );
  return tags ? <span className="fx-club">{link}<StyleTags team={team} compact /></span> : link;
}
