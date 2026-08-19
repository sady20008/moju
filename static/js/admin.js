document.querySelectorAll('.toggle-active').forEach((btn) => {
  btn.addEventListener('click', async () => {
    const id = btn.dataset.id;
    const res = await fetch(`/admin/products/${id}/toggle`, { method: 'POST' });
    const data = await res.json();
    if (data.ok) {
      btn.textContent = data.is_active ? 'Active' : 'Off';
      btn.dataset.active = data.is_active ? '1' : '0';
    }
  });
});

document.querySelectorAll('.toggle-feature').forEach((btn) => {
  btn.addEventListener('click', async () => {
    const id = btn.dataset.id;
    const res = await fetch(`/admin/products/${id}/feature`, { method: 'POST' });
    const data = await res.json();
    if (data.ok) {
      btn.textContent = data.is_featured ? '★' : '☆';
    }
  });
});
