// site footer: data sources on every page, plus an optional line a page can add (e.g. when data was updated)
export default function Footer({ children }) {
  return (
    <footer>
      Fixtures and results: Fantasy Premier League. Match stats: football-data.co.uk. Players: Fantasy Premier League, Sportmonks and Transfermarkt. Predictions are analysis, not betting advice.
      {children && <span className="updated">{children}</span>}
    </footer>
  );
}
