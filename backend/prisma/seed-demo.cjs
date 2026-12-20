// Tạo hai tài khoản demo đã kích hoạt; chạy lại không đổi dữ liệu chuyến đi.
const { PrismaClient } = require('@prisma/client');
const bcrypt = require('bcrypt');
const db = new PrismaClient();
(async () => {
  if (!process.env.DEMO_PASSWORD) throw new Error('Thiếu DEMO_PASSWORD');
  const password_hash = await bcrypt.hash(process.env.DEMO_PASSWORD, 10);
  for (const n of [1, 2]) {
    const email = `demo${n}@tripplanner.test`;
    await db.user.upsert({
      where: { email },
      update: { password_hash, is_verified: true },
      create: { email, password_hash, full_name: `Demo ${n}`, is_verified: true },
    });
  }
})().finally(() => db.$disconnect());
