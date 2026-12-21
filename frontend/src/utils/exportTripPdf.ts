import { tripCover } from '@/services/tripCover';
import type { TripDay } from '@/types/planner.type';

export interface PdfExportPayload {
  title: string;
  destination: string;
  description?: string;
  startDate?: string;
  endDate?: string;
  coverImage?: string;
  members?: string[];
  days: TripDay[];
  checklists?: Array<{ item_name: string; category?: string | null; is_checked: boolean }>;
}

const escapeHtml = (unsafe?: string | null): string => {
  if (!unsafe) return '';
  return String(unsafe)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
};

const safeImageUrl = (url?: string | null): string => {
  if (!url) return '';
  const trimmed = url.trim();
  if (/^https?:\/\/.+/i.test(trimmed) || trimmed.startsWith('/') || /^(blob:|data:image\/(png|jpeg|webp);base64,)/i.test(trimmed)) {
    return escapeHtml(trimmed);
  }
  return '';
};

const CATEGORY_VI: Record<string, string> = {
  ATTRACTION: 'Tham quan',
  SIGHTSEEING: 'Tham quan',
  RESTAURANT: 'Ăn uống',
  FOOD: 'Ăn uống',
  HOTEL: 'Lưu trú',
  TRANSPORT: 'Di chuyển',
  OTHER: 'Khác',
};

const formatDate = (d?: string) => {
  if (!d) return '';
  try {
    return new Date(d).toLocaleDateString('vi-VN');
  } catch {
    return d;
  }
};

export function exportTripToPdf(payload: PdfExportPayload) {
  const printWindow = window.open('', '_blank', 'width=960,height=800');
  if (!printWindow) {
    alert('Trình duyệt đã chặn cửa sổ bật lên (Pop-up). Vui lòng cho phép mở pop-up để xuất cẩm nang PDF!');
    return;
  }

  const cover = tripCover(payload.destination, payload.coverImage);
  const coverSrc = safeImageUrl(cover.startsWith('/') ? window.location.origin + cover : cover);
  const dateRangeText =
    payload.startDate && payload.endDate
      ? `${formatDate(payload.startDate)} – ${formatDate(payload.endDate)}`
      : `${payload.days.length} ngày`;

  const membersListHtml =
    payload.members && payload.members.length > 0
      ? payload.members.map((m) => `<span class="chip">${escapeHtml(m)}</span>`).join('')
      : '<span class="chip">Chuyến đi cá nhân</span>';

  const daysHtml = payload.days
    .map((day) => {
      const rows =
        day.places.length > 0
          ? day.places
              .map(
                (p, idx) => `
              <tr>
                <td class="col-num">${idx + 1}</td>
                <td class="col-time">${escapeHtml(p.startTime || '--:--')}${p.durationMinutes ? `<div class="muted">${p.durationMinutes} phút</div>` : ''}</td>
                <td>
                  <div class="place-name">${escapeHtml(p.placeName)}</div>
                  ${p.formattedAddress ? `<div class="place-addr">${escapeHtml(p.formattedAddress)}</div>` : ''}
                  ${p.notes ? `<div class="place-note">${escapeHtml(p.notes)}</div>` : ''}
                </td>
                <td class="col-cat"><span class="cat-badge">${escapeHtml(CATEGORY_VI[p.category] || 'Khác')}</span>
                  ${Number.isFinite(p.latitude) && Number.isFinite(p.longitude) && (p.latitude || p.longitude)
                    ? `<br><a href="https://www.google.com/maps/search/?api=1&amp;query=${p.latitude},${p.longitude}">Bản đồ ↗</a>` : ''}
                </td>
              </tr>`,
              )
              .join('')
          : `<tr><td colspan="4" class="empty-row">Chưa có địa điểm cho ngày này.</td></tr>`;

      return `
        <section class="day-block ${day.places.length <= 4 ? 'compact' : ''}">
          <div class="day-header">
            <h2>Ngày ${day.dayNumber}</h2>
            <span>${escapeHtml(formatDate(day.date))} • ${day.places.length} điểm dừng</span>
          </div>
          <table>
            <thead>
              <tr>
                <th style="width:42px">#</th>
                <th style="width:92px">Thời gian</th>
                <th>Địa điểm & Ghi chú</th>
                <th style="width:100px">Phân loại</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </section>
      `;
    })
    .join('');

  const checklistHtml =
    payload.checklists && payload.checklists.length > 0
      ? `
      <div class="checklist-grid">
        ${payload.checklists
          .map(
            (item) => `
          <div class="check-item">
            <span>${item.is_checked ? '☑' : '☐'}</span>
            <span class="${item.is_checked ? 'done' : ''}">${escapeHtml(item.item_name)}</span>
            <small>(${escapeHtml(item.category || 'Khác')})</small>
          </div>
        `,
          )
          .join('')}
      </div>`
      : '<p class="muted">Chưa có danh sách hành lý.</p>';

  const stopCount = payload.days.reduce((sum, day) => sum + day.places.length, 0);
  const html = `<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<link rel="icon" type="image/svg+xml" sizes="any" href="/favicon.svg?v=tripplanner-1" />
<title>${escapeHtml(payload.title)} · TripPlanner</title>
<style>
  @page { size:A4; margin:13mm 14mm 15mm }
  * { box-sizing:border-box }
  body { margin:0; font:10pt/1.48 Arial,sans-serif; color:#162c43; overflow-wrap:anywhere;
    print-color-adjust:exact; -webkit-print-color-adjust:exact }
  @media screen {
    html { background:#e7eef1 }
    body { max-width:210mm; margin:20px auto; background:white; padding:14mm; box-shadow:0 6px 32px #23374820 }
  }
  header,.day-header,footer { display:flex; align-items:center; justify-content:space-between; gap:12px }
  header { margin-bottom:14px; color:#456174; font-size:9pt }
  header img { width:30px; height:30px; vertical-align:middle; margin-right:3px }
  header b { white-space:nowrap; font-size:16pt; letter-spacing:-.7px; color:#11233d }
  header b span { color:#007fb5 }
  .hero { display:flex; background:#edf7f5; border-radius:14px; overflow:hidden; break-inside:avoid }
  .summary { flex:1; padding:20px; min-width:0; align-self:center }
  .hero img { width:40%; height:156px; object-fit:cover; align-self:center }
  h1 { margin:6px 0 10px; font-size:21pt; line-height:1.18; letter-spacing:-.6px }
  .eyebrow { font-weight:bold; letter-spacing:1px; text-transform:uppercase; color:#096d69; font-size:9pt }
  .team { margin:12px 0 18px; color:#465c6d }
  .chip + .chip:before { content:'  ·  '; white-space:pre }
  .day-block { margin:0 0 20px }
  .compact, tr, .check-item, .emergency-box { break-inside:avoid }
  .day-header { border-bottom:2px solid #137f78; padding-bottom:5px; color:#096d69; break-after:avoid }
  h2,h3 { margin:0; font-size:14pt }
  table { width:100%; border-collapse:collapse; table-layout:fixed; text-align:left }
  th,td { padding:8px 6px; vertical-align:top; border-bottom:1px solid #dde6e9 }
  th { background:#f3f7f8; color:#496073; font-size:9pt }
  .col-num,.col-time { color:#086c66; font-weight:bold; font-variant-numeric:tabular-nums }
  .muted,.place-addr,.cat-badge,small { color:#516779; font-size:9pt; font-weight:normal }
  .place-name { font-weight:bold; font-size:10.5pt }
  .place-note { margin-top:3px; white-space:pre-line; color:#6c512d; font-size:9pt }
  a { color:#006f76; text-decoration:none; font-size:9pt }
  .emergency-box { padding:14px 16px; background:#fff7e9; border-left:3px solid #cd8930; margin:18px 0 }
  h3 { font-size:12pt; break-after:avoid; margin-bottom:6px }
  .checklist-grid { columns:2; column-gap:20px }
  .check-item { padding:4px 0 }
  .done { color:#566c77; text-decoration:line-through }
  footer { margin-top:18px; border-top:1px solid #d6e4e9; padding-top:8px; font-size:9pt; color:#536677 }
</style>
</head>
<body>
  <header><b><img src="/favicon.svg" alt="">Trip<span>Planner</span></b><span>${escapeHtml(dateRangeText)}</span></header>
  <div class="hero">
    <div class="summary">
      <div class="eyebrow">${escapeHtml(payload.destination)}</div>
      <h1>${escapeHtml(payload.title)}</h1>
      ${payload.days.length} ngày &nbsp;·&nbsp; ${stopCount} điểm dừng
    </div>
    ${coverSrc ? `<img src="${coverSrc}" alt="" referrerpolicy="no-referrer">` : ''}
  </div>
  ${payload.description ? `<p>${escapeHtml(payload.description)}</p>` : ''}
  <div class="team"><strong>Đồng hành</strong> &nbsp; ${membersListHtml}</div>
  ${daysHtml}
  ${payload.checklists?.length ? `<h3>Hành lý · ${payload.checklists.filter(i => i.is_checked).length}/${payload.checklists.length} đã chuẩn bị</h3>${checklistHtml}` : ''}
  <div class="emergency-box">
    <h3>Trước giờ khởi hành</h3>
    Kiểm tra giấy tờ, vé và giờ nhận phòng. Lưu số liên hệ của nơi lưu trú để dùng khi mất mạng.
    <div>Khẩn cấp tại Việt Nam &nbsp;·&nbsp; Y tế 115 &nbsp;·&nbsp; Công an 113 &nbsp;·&nbsp; Cứu hỏa 114</div>
  </div>
  <footer><strong>TripPlanner</strong> <span>Ngày xuất ${new Date().toLocaleDateString('vi-VN')}</span></footer>
</body>
</html>`;

  printWindow.document.open();
  printWindow.document.write(html);
  printWindow.document.close();
  const images = Array.from(printWindow.document.images);
  const print = () => {
    if (printWindow.closed) return;
    images.forEach(image => { if (!image.naturalWidth) image.remove(); });
    printWindow.print();
  };
  void Promise.race([
    Promise.all(images.map(image => image.decode().catch(() => undefined))),
    new Promise(resolve => setTimeout(resolve, 6000)),
  ]).then(print);
}
