// Proxy cùng tên miền: trình duyệt chỉ thấy URL Pages, địa chỉ API nằm trong secret API_ORIGIN.
export async function onRequest({ request, env }) {
  const { pathname, search } = new URL(request.url);
  const upstream = await fetch(new Request(env.API_ORIGIN + pathname + search, request), { redirect: 'manual' });
  const response = new Response(upstream.body, upstream);
  const cookies = upstream.headers.getSetCookie();
  response.headers.delete('set-cookie');
  // Backend chạy NODE_ENV=development (dữ liệu AI mẫu) nên không tự gắn cờ Secure.
  for (const c of cookies) response.headers.append('set-cookie', /;\s*secure/i.test(c) ? c : `${c}; Secure`);
  return response;
}
