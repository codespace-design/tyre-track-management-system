// UI enhancements shared across pages
(function(){
  document.addEventListener('DOMContentLoaded', function () {
    // Tooltips
    if (window.bootstrap && document.querySelector('[data-bs-toggle="tooltip"]')) {
      document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => new bootstrap.Tooltip(el));
    }
    // Auto-dismiss alerts
    setTimeout(() => {
      document.querySelectorAll('.alert').forEach(a => a.classList.add('fade'));
      setTimeout(() => document.querySelectorAll('.alert').forEach(a => a.remove()), 600);
    }, 4000);
    // Reveal-on-scroll
    const targets = document.querySelectorAll('.card, table, .reveal');
    const flag = new IntersectionObserver((entries) => {
      entries.forEach(e => { if (e.isIntersecting) { e.target.classList.add('show'); flag.unobserve(e.target); } });
    }, { threshold: .1 });
    targets.forEach(el => { el.classList.add('reveal'); flag.observe(el); });
    // Form validation
    document.querySelectorAll('form').forEach(form => {
      form.addEventListener('submit', function (event) {
        if (!form.checkValidity()) {
          event.preventDefault(); event.stopPropagation();
          form.classList.add('was-validated');
          const firstInvalid = form.querySelector(':invalid');
          if (firstInvalid) firstInvalid.focus({ preventScroll: false });
        } else {
          const btn = form.querySelector('button[type="submit"], button:not([type])');
          if (btn) {
            btn.disabled = true;
            const orig = btn.innerHTML;
            btn.setAttribute('data-orig', orig);
            btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Processing...';
            setTimeout(() => { try { btn.disabled = false; btn.innerHTML = btn.getAttribute('data-orig') || orig; } catch(e){} }, 5000);
          }
        }
      }, false);
    });
    // Enforce number input min/max
    document.querySelectorAll('input[type="number"]').forEach(inp => {
      inp.addEventListener('input', () => {
        const min = inp.min !== '' ? parseFloat(inp.min) : null;
        const max = inp.max !== '' ? parseFloat(inp.max) : null;
        let val = inp.value === '' ? null : parseFloat(inp.value);
        if (val !== null) {
          if (min !== null && val < min) inp.value = min;
          if (max !== null && val > max) inp.value = max;
        }
      });
    });
  });
})();


