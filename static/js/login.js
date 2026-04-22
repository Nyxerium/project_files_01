// loginApp() ist eine normale Funktion — KEIN Alpine.data().
// Alpine ruft loginApp() auf wenn es x-data="loginApp()" auf dem body verarbeitet.
// Diese Datei muss NUR in login.html eingebunden werden.

function loginApp() {
  return {
    username:   '',
    password:   '',
    loginError: '',
    errorType:  '',   // 'cred' = falsches PW (Input rot markieren), 'other' = sonstiger Fehler
    loading:    false,

    async login() {
      if (!this.username || !this.password) return;
      this.loading = true;
      this.loginError = '';
      this.errorType  = '';

      try {
        const res = await fetch('/api/auth/login', {
          method:  'POST',
          headers: { 'Content-Type': 'application/json' },
          body:    JSON.stringify({ username: this.username, password: this.password }),
        });

        if (res.ok) {
          const data = await res.json();
          localStorage.setItem('sth_token', data.token);
          window.location.href = '/static/app.html';
        } else {
          this.errorType = res.status === 401 ? 'cred' : 'other';
          const msgs = {
            401: 'Invalid username or password.',
            403: 'Access denied. OTOBO agent role required.',
          };
          this.loginError = msgs[res.status] || 'Login failed. Please try again.';
        }
      } catch (e) {
        this.loginError = 'Connection error. Please try again.';
      } finally {
        this.loading = false;
      }
    },
  }
}
