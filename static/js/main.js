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
