// 主世界 token 钩子 —— 用 CDP 执行，用于抓 X-token
// 用法：await tab.sendCdpCommand('Runtime.evaluate', {expression: <本文件全文>, returnByValue: true})
// 之后在页面上点一次「查询」，再读
//   await tab.sendCdpCommand('Runtime.evaluate', {expression: "String(window.__btok||'')", returnByValue: true})
// 拿到 token 即可复用多次；同一登录会话内不变，换会话 / 重新登录后需重抓。

(function () {
  if (window.__btokS) return 'already';
  window.__btokS = 1;

  var of = window.fetch;
  if (of) {
    window.fetch = function (i, init) {
      try {
        var u = typeof i === 'string' ? i : (i && i.url);
        if (u && String(u).indexOf('/v2/search') >= 0 && init && init.headers && init.headers['X-token']) {
          window.__btok = init.headers['X-token'];
        }
      } catch (e) {}
      return of.apply(this, arguments);
    };
  }

  var P = XMLHttpRequest.prototype, oO = P.open, oS = P.setRequestHeader, oN = P.send;
  P.open = function (m, u) {
    this.__u3 = String(u);
    if (String(u).indexOf('/v2/search') >= 0) window.__btok = null;
    return oO.apply(this, arguments);
  };
  P.setRequestHeader = function (k, v) {
    if (this.__u3 && this.__u3.indexOf('/v2/search') >= 0 && String(k).toLowerCase() === 'x-token') {
      window.__btok = v;
    }
    return oS.apply(this, arguments);
  };
  P.send = function () { return oN.apply(this, arguments); };

  return 'ok';
})()
