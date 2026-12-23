(function () {
  'use strict';
  // 過ぎた日付を、開いた日（日本時間）に合わせて直す（改善案22 T-3）。ブラウザの中だけで計算する（送信も保存もしない）。
  function todayJapan() {
    try {
      var text = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tokyo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
      var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
      if (m) { return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])); }
    } catch (e) { /* 下の、ブラウザの日付を使う */ }
    var d = new Date();
    return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  }
  function stamp(text) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text || '');
    return m ? Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : NaN;
  }
  function dayText(t) {
    var d = new Date(t);
    return d.getUTCFullYear() + '年' + (d.getUTCMonth() + 1) + '月' + d.getUTCDate() + '日（' + '日月火水木金土'.charAt(d.getUTCDay()) + '）';
  }
  var today = todayJapan();
  function mark(node, t) {
    if (!(t <= today)) { return; }
    var span = document.createElement('span');
    span.className = 'days-until';
    span.textContent = t < today ? '終了' : '今日';
    node.parentNode.insertBefore(span, node.nextSibling);
  }
  var i, next = null;
  // 会社ページの表。1行は 基準日・権利付き最終日・権利落ち日 の順
  var records = document.querySelectorAll('time[data-record-date]');
  for (i = 0; i < records.length; i++) {
    var last = records[i].parentNode.parentNode.getElementsByTagName('time')[1];
    var t = stamp(last.getAttribute('datetime'));
    if (!next && t >= today) { next = { t: t, last: last.getAttribute('datetime'), record: records[i].getAttribute('datetime') }; }
    mark(last, t);
  }
  // 会社ページの要点
  var main = document.querySelector('time[data-next-date]');
  if (main) {
    var shown = stamp(main.getAttribute('datetime'));
    if (shown < today && next) {
      shown = next.t;
      main.setAttribute('datetime', next.last);
      main.textContent = dayText(shown);
      var sub = main.parentNode.querySelector('.sub');
      if (sub) { sub.textContent = '基準日 ' + dayText(stamp(next.record)); }
    }
    mark(main, shown);
  }
  // トップの「写真で見る」のカード
  var cards = document.querySelectorAll('[data-last-day]');
  for (i = 0; i < cards.length; i++) { mark(cards[i], stamp(cards[i].getAttribute('data-last-day'))); }
})();
