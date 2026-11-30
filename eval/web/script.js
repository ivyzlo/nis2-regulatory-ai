document.querySelectorAll('.examples button').forEach(function (button) {
  button.addEventListener('click', function () {
    document.getElementById('question').value = button.dataset.question;
    var country = document.querySelector('input[name=country][value="' + button.dataset.country + '"]');
    if (country) country.checked = true;
  });
});

document.querySelector('form').addEventListener('submit', function () {
  var button = document.getElementById('go');
  var all = document.querySelector('input[name=model]:checked').value === 'all';
  button.disabled = true;
  button.textContent = all ? 'Asking all three models…' : 'Checking the evidence…';
});

document.querySelectorAll('a.cite').forEach(function (link) {
  link.addEventListener('click', function () {
    document.getElementById('evidence').open = true;
  });
});
