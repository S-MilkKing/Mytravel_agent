<template>
  <a-config-provider :theme="{ token: { colorPrimary: '#185b55', borderRadius: 8 } }">
    <header class="masthead"><div class="brand"><i aria-hidden="true">↗</i> MyAgent <span>旅行手册</span></div></header>
    <main><router-view /></main>
  </a-config-provider>
</template>

<style>
body { margin: 0; color: #183737; background: #f3f6f4; font-family: 'Segoe UI','Microsoft YaHei',sans-serif; }
.masthead { background: #fff; border-bottom: 1px solid #d9e4df; }
.brand { max-width: 1192px; margin: auto; padding: 16px 24px; display: flex; align-items: center; gap: 10px; font-size: 19px; font-weight: 700; letter-spacing: -.04em; }
.brand i { display: grid; place-items: center; width: 30px; height: 30px; border-radius: 9px; background: #185b55; color: white; font: bold 22px/1 sans-serif; }
.brand span { border-left: 1px solid #b7cbc5; padding-left: 12px; margin-left: 4px; font-size: 13px; font-weight: 500; letter-spacing: .12em; }
:focus-visible { outline: 3px solid #bd691a; outline-offset: 3px; }
</style>

