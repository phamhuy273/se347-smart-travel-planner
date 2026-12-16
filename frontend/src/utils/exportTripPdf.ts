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
  if (/^https?:\/\/.+/i.test(trimmed) || trimmed.startsWith('/')) {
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

  const coverSrc = safeImageUrl(payload.coverImage);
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
                  ${p.formattedAddress ? `<div class="place-addr">📍 ${escapeHtml(p.formattedAddress)}</div>` : ''}
                  ${p.notes ? `<div class="place-note">📝 ${escapeHtml(p.notes)}</div>` : ''}
                </td>
                <td class="col-cat"><span class="cat-badge">${escapeHtml(CATEGORY_VI[p.category] || 'Khác')}</span></td>
              </tr>`,
              )
              .join('')
          : `<tr><td colspan="4" class="empty-row">Chưa có địa điểm cho ngày này.</td></tr>`;

      return `
        <section class="day-block">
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

  const html = `<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <title>Cẩm nang - ${escapeHtml(payload.title)}</title>
  <style>
    @page { size: A4 portrait; margin: 14mm 15mm; }
    * { box-sizing: border-box; }
    body { font-family: "Segoe UI", Roboto, Arial, sans-serif; color: #0f172a; margin: 0; font-size: 12.5px; line-height: 1.5; }
    .cover-page { page-break-after: always; display: flex; flex-direction: column; justify-content: space-between; min-height: 250mm; border: 1px solid #e2e8f0; border-radius: 14px; padding: 28px; background: #f8fafc; }
    .brand { font-size: 13px; font-weight: 800; letter-spacing: 1px; color: #0d9488; text-transform: uppercase; }
    .cover-img { width: 100%; height: 240px; object-fit: cover; border-radius: 12px; margin: 18px 0; border: 1px solid #cbd5e1; }
    h1 { font-size: 28px; margin: 8px 0; color: #0f172a; }
    .meta-box { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 18px; margin-top: 14px; }
    .chip { display: inline-block; padding: 3px 10px; border-radius: 999px; background: #e0f2fe; color: #0369a1; font-weight: 700; font-size: 11px; margin: 3px 4px 0 0; }
    .day-block { margin-bottom: 18px; break-inside: avoid; }
    .day-header { display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid #0d9488; padding-bottom: 4px; margin-bottom: 8px; }
    .day-header h2 { margin: 0; font-size: 16px; color: #0f766e; }
    .day-header span { font-size: 11.5px; color: #64748b; font-weight: 600; }
    table { width: 100%; border-collapse: collapse; margin-bottom: 10px; }
    th, td { border: 1px solid #e2e8f0; padding: 7px 9px; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; font-size: 11px; text-transform: uppercase; color: #475569; }
    .col-num { text-align: center; font-weight: 800; color: #0d9488; }
    .col-time { font-weight: 700; color: #1e293b; }
    .place-name { font-weight: 700; font-size: 13px; color: #0f172a; }
    .place-addr { font-size: 11px; color: #475569; margin-top: 2px; }
    .place-note { font-size: 11px; color: #92400e; background: #fffbeb; padding: 3px 6px; border-radius: 4px; margin-top: 4px; }
    .cat-badge { display: inline-block; padding: 2px 7px; border-radius: 6px; background: #f1f5f9; font-size: 10.5px; font-weight: 700; }
    .muted { color: #64748b; font-size: 11px; }
    .empty-row { text-align: center; color: #94a3b8; font-style: italic; }
    .info-section { page-break-before: always; }
    .emergency-box { border: 1px solid #fecaca; background: #fef2f2; border-radius: 10px; padding: 14px 18px; margin-bottom: 18px; }
    .emergency-box h3 { margin: 0 0 8px; color: #991b1b; font-size: 14px; }
    .checklist-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px 14px; }
    .check-item { font-size: 12px; padding: 4px 0; border-bottom: 1px dashed #e2e8f0; }
    .check-item .done { text-decoration: line-through; color: #94a3b8; }
  </style>
</head>
<body>
  <div class="cover-page">
    <div>
      <div class="brand">Wanderflow • Cẩm nang du lịch cá nhân hóa</div>
      ${coverSrc ? `<img class="cover-img" src="${coverSrc}" alt="${escapeHtml(payload.title)}" />` : ''}
      <h1>${escapeHtml(payload.title)}</h1>
      <p style="font-size:15px;color:#334155;font-weight:600;margin:4px 0">📍 Điểm đến: ${escapeHtml(payload.destination)}</p>
      <p style="font-size:13px;color:#475569;margin:4px 0">🗓️ Thời gian: ${escapeHtml(dateRangeText)}</p>
      ${payload.description ? `<p style="margin-top:12px;color:#475569">${escapeHtml(payload.description)}</p>` : ''}
      <div class="meta-box">
        <div style="font-weight:700;font-size:12px;margin-bottom:6px">👥 Thành viên đồng hành:</div>
        ${membersListHtml}
      </div>
    </div>
    <div style="text-align:right;font-size:11px;color:#64748b">
      Xuất từ hệ thống Wanderflow • Ngày in: ${new Date().toLocaleDateString('vi-VN')}
    </div>
  </div>

  <div>
    ${daysHtml}
  </div>

  <div class="info-section">
    <div class="emergency-box">
      <h3>🚨 Thông tin khẩn cấp tại Việt Nam & Lưu ý chung</h3>
      <ul style="margin:0;padding-left:18px;font-size:12px">
        <li><strong>Cấp cứu y tế:</strong> 115 &nbsp;|&nbsp; <strong>Công an:</strong> 113 &nbsp;|&nbsp; <strong>Cứu hỏa:</strong> 114</li>
        <li>Kiểm tra kỹ giờ check-in khách sạn, mã đặt vé và giấy tờ tùy thân (CCCD/Hộ chiếu) trước giờ khởi hành.</li>
        <li>Lưu sẵn số điện thoại tài xế, hướng dẫn viên hoặc lễ tân khách sạn khi di chuyển ở khu vực sóng yếu.</li>
      </ul>
    </div>

    <div class="meta-box">
      <h3 style="margin:0 0 10px;font-size:14px">🎒 Danh sách chuẩn bị hành lý</h3>
      ${checklistHtml}
    </div>
  </div>

  <script>
    window.onload = function() {
      setTimeout(function() { window.print(); }, 350);
    };
  </script>
</body>
</html>`;

  printWindow.document.open();
  printWindow.document.write(html);
  printWindow.document.close();
}
