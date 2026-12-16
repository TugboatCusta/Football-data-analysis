import { onLink, teamUrl } from "../../helpers/nav.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

export default function FixtureTeam({ team, home = false }) {
  return (
    <a className="team" href={teamUrl(team)} onClick={onLink}>
      {!home && <ClubBadge team={team} />}
      <span className="name">{team}</span>
      {home && <ClubBadge team={team} />}
    </a>
  );
}
