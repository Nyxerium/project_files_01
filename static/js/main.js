// main.js — Alpine.data muss INNERHALB alpine:init Event stehen.
// Sonst: Alpine ist noch nicht geladen wenn main.js ausgeführt wird.
// Diese Datei wird NUR in app.html eingebunden.

document.addEventListener("alpine:init", () => {
  Alpine.data("app", () => ({

    // Konfiguration
    otoboBaseUrl: "https://ticket.testex.com/otobo/index.pl",

    // Auth State
    token:       null,
    currentUser: null,

    // Search State
    query:       "",
    loading:     false,
    searchError: null,
    noMatch:     false,
    hasSearched: false,

    // Results State
    topResults:     [],
    moreResults:    [],
    totalMatches:   0,
    thresholdPct:   0,
    activeTab:      "top",        // "top" | "more"
    selectedTicket: null,

    // Initialisierung (läuft bei jedem F5-Reload)
    init() {
      const token = localStorage.getItem("sth_token");
      if (token) {
        try {
          const payload = JSON.parse(atob(token.split(".")[1]));
          if (payload.exp * 1000 > Date.now()) {
            this.token       = token;
            this.currentUser = payload.sub;
          } else {
            localStorage.removeItem("sth_token");
            window.location.href = "/static/login.html";
          }
        } catch (e) {
          localStorage.removeItem("sth_token");
          window.location.href = "/static/login.html";
        }
      } else {
        window.location.href = "/static/login.html";
      }
    },

    // Suche: POST /api/search
    async search() {
      if (!this.query.trim()) return;

      // Client-seitige Validierung vor dem Request
      if (this.query.length > 2000) {
        this.searchError   = "Input too long. Max: 2000 characters.";
        this.hasSearched   = true;
        this.noMatch       = false;
        this.topResults    = [];
        this.moreResults   = [];
        this.selectedTicket = null;
        return;
      }

      this.loading     = true;
      this.searchError = null;
      this.noMatch     = false;
      this.hasSearched = true;

      try {
        const res = await fetch("/api/search", {
          method:  "POST",
          headers: {
            "Content-Type":  "application/json",
            "Authorization": `Bearer ${this.token}`,
          },
          body: JSON.stringify({ query: this.query }),
        });

        if (res.status === 401) { this.logout(); return; }
        if (res.status === 422) {
          this.searchError = "Input too long. Max: 2000 characters."; return;
        }
        if (res.status === 503) {
          this.searchError = "Service temporarily unavailable. Please try again later."; return;
        }

        const data = await res.json();
        this.noMatch        = data.no_match;
        this.topResults     = data.top_results    ?? [];
        this.moreResults    = data.more_results   ?? [];
        this.totalMatches   = data.total_matches  ?? 0;
        this.thresholdPct   = data.threshold_pct  ?? 0;
        this.selectedTicket = data.top_results?.[0] ?? null;
        this.activeTab      = "top";

      } catch (e) {
        this.searchError = "An unexpected error occurred.";
      } finally {
        this.loading = false;
      }
    },

    // KI HINWEIS: Dieser Zusatz wurde mit KI erstellt und reinkopiert.
    // Aufgrund von Stakeholder- und Agenten-Feedback umgesetzt.
    // Teilt combined_text in einzelne Article-Blöcke auf — zwei Trennmuster:
    //
    // 1. OTOBO-Timestamp-Zeilen (aus Outlook/E-Mail):
    //    Beispiel: "09.07.2025 13:27 (Europe/Berlin) - Marc Hiltebrand schrieb:"
    //
    // 2. Direkte OTOBO-Agenten-Antworten (kein Timestamp, nur Pfeil):
    //    Muster: Leerzeile + "->" + Zeile beginnt mit Grussformel (Dear/Liebe/Hello/Hallo)
    //    Beispiel: "\n\n->\nDear Nilgün,"
    //
    // Der Lookahead (?=...) stellt sicher dass die Trennzeile selbst erhalten bleibt.
    splitArticles(text) {
      if (!text) return [];

      // Schritt 1: Split auf Timestamp-Zeilen
      let parts = text.split(/(?=\d{2}[./]\d{2}[./]\d{4}\s+\d{2}:\d{2}\s+\([^)]+\)\s+-\s+)/);

      // Schritt 2: Jeden Block nochmals splitten auf "->" + Grussformel
      const greetingPattern = /\n\n(?=->[\r\n]+(?:Dear|Liebe|Lieber|Hello|Hallo|Hi\b))/i;
      parts = parts.flatMap(p => p.split(greetingPattern));

      // KI HINWEIS: Dieser Zusatz wurde mit KI erstellt und reinkopiert.
      // Aufgrund von Stakeholder- und Agenten-Feedback umgesetzt.
      // Filtert Blöcke die nur aus einem verwaisten Timestamp-Header bestehen —
      // also Zeilen wie "19/09/2024 15:55 (Europe/Berlin) - Enya wrote:" ohne Inhalt danach.
      // Entsteht weil die Pipeline ">"-Zitate entfernt aber den Header davor stehen lässt.
      const timestampOnly = /^\d{2}[./]\d{2}[./]\d{4}\s+\d{2}:\d{2}\s+\([^)]+\)\s+-\s+.+$/;
      return parts
        .map(p => p.trim())
        .filter(p => p.length > 0)
        .filter(p => {
          const lines = p.split('\n').map(l => l.trim()).filter(l => l.length > 0);
          return !(lines.length === 1 && timestampOnly.test(lines[0]));
        });
    },

    // Score Badge Klasse
    badgeClass(pct) {
      if (pct >= 75) return "score-fuchsia";  // Fuchsia
      if (pct >= 71) return "score-yellow";   // Gelb
      return "score-grey";                    // Grau (55–70%)
    },

    // Clear: zurück zur Spotlight-Ansicht
    clear() {
      this.query          = "";
      this.topResults     = [];
      this.moreResults    = [];
      this.selectedTicket = null;
      this.hasSearched    = false;
      this.noMatch        = false;
      this.searchError    = null;
    },

    logout() {
      localStorage.removeItem("sth_token");
      this.token          = null;
      this.currentUser    = null;
      this.topResults     = [];
      this.moreResults    = [];
      this.selectedTicket = null;
      window.location.href = "/static/login.html";
    },

  }))
})
