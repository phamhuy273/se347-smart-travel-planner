const { chromium } = require('playwright');
const { PrismaClient } = require(
  process.cwd() + '/node_modules/@prisma/client',
);
const assert = require('node:assert/strict');
const db = new PrismaClient();
(async () => {
  assert.equal(
    new URL(process.env.DATABASE_URL).searchParams.get('schema'),
    'ai_verify_95575d61',
  );
  assert.ok(
    ['localhost', '127.0.0.1'].includes(
      new URL(process.env.DATABASE_URL).hostname,
    ),
  );
  const password = 'Aa!' + require('crypto').randomUUID();
  const u = await db.user.create({
    data: {
      email: Date.now() + '@example.com',
      password_hash: await require(process.cwd() + '/node_modules/bcrypt').hash(
        password,
        10,
      ),
      full_name: 'AI Demo',
      is_verified: true,
    },
  });
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({
    viewport: { width: 1280, height: 850 },
  });
  page.setDefaultTimeout(8500);
  page.on('pageerror', (e) => console.log(e.message.slice(0, 160)));
  page.on('response', (r) => {
    if (r.url().includes('/ai') && r.url().includes('3002'))
      console.log(r.status(), r.url());
  });
  const click = (t) => page.getByText(t, { exact: true }).first().click();
  try {
    await page.goto('http://localhost:5173/login', {
      waitUntil: 'domcontentloaded',
    });
    await page.getByPlaceholder('Nhập email của bạn').fill(u.email);
    await page
      .getByPlaceholder('Nhập mật khẩu', { exact: true })
      .fill(password);
    await page.locator('button[type=submit]').first().click();
    await page.waitForURL((url) => !url.pathname.includes('login'));
    await page.goto('http://localhost:5173/trips', {
      waitUntil: 'domcontentloaded',
    });
    await click('Tạo chuyến đi');
    await page.locator('.create-trip-form').waitFor();
    await page.getByRole('button', { name: 'Trợ lý AI', exact: true }).click();
    await page.getByText(/Đang dùng dữ liệu mẫu/).waitFor();
    await page.setViewportSize({ width: 375, height: 780 });
    await page.getByPlaceholder('Hà Nội', { exact: true }).fill('Hà Nội');
    await page.getByPlaceholder('Ninh Bình', { exact: true }).fill('Ninh Bình');
    await page.locator('.assistant input[type=date]').fill('2027-02-01');
    const width = () =>
      page
        .locator('.create-trip-modal')
        .evaluate((e) => [
          e.scrollWidth,
          e.clientWidth,
          e.getBoundingClientRect().right,
        ]);
    console.log('mobile form', await width());
    await click('Xem trước lịch trình');
    await page.getByText('Dữ liệu mẫu · Không dùng để đặt dịch vụ').waitFor();
    console.log('mobile preview', await width());
    await click('Tạo chuyến riêng tư mới');
    await page.waitForURL('**/planner/*');
    const first = page.url();
    await page.setViewportSize({ width: 1280, height: 850 });
    await page.getByRole('button', { name: 'Trợ lý AI', exact: true }).click();
    await page.getByText(/Yêu cầu và phiên bản/).waitFor();
    await page.locator('.assistant input[type=number]').last().fill('6000000');
    await click('Xem trước lịch trình');
    await click('Tạo chuyến riêng tư mới');
    await page.waitForURL((url) => url.href !== first);
    await page.getByRole('button', { name: 'Trợ lý AI', exact: true }).click();
    await click('Yêu cầu và phiên bản đã lưu (2)');
    await page.locator('details button:enabled').first().click();
    await page.waitForURL(first);
    const trips = await db.trip.findMany({
      where: { owner_id: u.id },
      include: { ai_plan: true, days: true, place_items: true },
      orderBy: { created_at: 'asc' },
    });
    assert.deepEqual(
      trips.map((t) => [
        t.visibility,
        t.days.length,
        t.place_items.length,
        t.ai_plan.request.budget,
      ]),
      [
        ['PRIVATE', 2, 4, 5000000],
        ['PRIVATE', 2, 4, 6000000],
      ],
    );
    await page.goto('http://localhost:5173/trips', {
      waitUntil: 'domcontentloaded',
    });
    await click('Tạo chuyến đi');
    await page.getByPlaceholder('Ví dụ: Khám phá Đà Lạt').fill('Thủ công');
    await page
      .getByPlaceholder('Thành phố, quốc gia')
      .fill('Hà Nội');
    const dates = page.locator('.create-trip-form input[type=date]');
    await dates.first().fill('2027-03-01');
    await dates.last().fill('2027-03-03');
    await page.locator('.create-trip-form button[type=submit]').click();
    await page.locator('.create-trip-form').waitFor({ state: 'hidden' });
    const manual = await db.trip.findFirst({
      where: { owner_id: u.id, title: 'Thủ công' },
      include: { days: true },
    });
    assert.equal(manual.days.length, 3);
    await page.goto('http://localhost:5173/planner/' + manual.id);
    const addDay = page.getByRole('button', { name: 'Thêm ngày', exact: true });
    await addDay.waitFor();
    await page.getByText('Trực tiếp', { exact: true }).first().waitFor();
    const token = await page.evaluate(() => localStorage.getItem('access_token'));
    let unblock;
    const gate = new Promise(resolve => { unblock = resolve; });
    let requests = 0;
    await page.route('**/trips/' + manual.id + '/days', async route => {
      requests++;
      await gate;
      await route.continue();
    });
    try {
      await addDay.click();
      assert.ok(await addDay.isDisabled());
      // Another client adds a stop while the local add-day request is blocked.
      const stop = await page.request.post(
        'http://localhost:3002/api/v1/trips/' + manual.id + '/places',
        {
          headers: { Authorization: 'Bearer ' + token },
          data: {
            trip_day_id: manual.days.find(day => day.day_number === 1).id,
            place_name: 'Hồ Gươm · Đồng bộ',
            latitude: 21.0285,
            longitude: 105.852,
          },
        },
      );
      assert.equal(stop.status(), 201);
      assert.ok(await page.getByRole('button', { name: /Thêm ngày 4/ }).isDisabled());
    } finally {
      unblock();
    }
    await page.getByText(/01 – 04\/03\/2027/).first().waitFor();
    assert.equal(requests, 1);
    await page.getByText('Hồ Gươm · Đồng bộ', { exact: true }).first().waitFor();
    await page.reload();
    await page.getByText(/01 – 04\/03\/2027/).first().waitFor();
    assert.equal(await db.tripDay.count({ where: { trip_id: manual.id } }), 4);
    console.log('PASS AI + manual + add day');
  } catch (e) {
    console.log(
      page.url(),
      (await page.locator('body').innerText()).slice(-600),
      e.message.slice(0, 450),
    );
    process.exitCode = 1;
  } finally {
    await browser.close();
    await db.user.delete({ where: { id: u.id } });
    await db.$disconnect();
  }
})();
