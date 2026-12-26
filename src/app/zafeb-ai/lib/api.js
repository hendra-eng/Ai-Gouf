// Lapisan pemanggilan API -- membungkus semua endpoint dari main.py.
// Ganti API_BASE_URL sesuai alamat server FastAPI kamu
// (mis. hasil `uvicorn main:app --reload --port 8000`, atau domain ngrok).
//
// Backend pakai JWT (lihat modules/auth.py) -- setelah login, respons
// membawa "token". Token itu disimpan lalu dikirim lewat header
// "Authorization: Bearer <token>" di setiap request berikutnya.

// [DIUBAH] Backend sudah disatukan lewat proxy next.config.mjs (rewrites
// /api/* -> backend FastAPI lokal). Jadi TIDAK perlu lagi domain backend
// terpisah di sini -- cukup path relatif "/api", otomatis diteruskan oleh
// Next.js sendiri ke backend yang jalan bareng lewat `npm run dev`.
// (NEXT_PUBLIC_API_BASE_URL masih bisa dipakai untuk override kalau
// backend di-deploy di domain lain sepenuhnya, tapi default-nya kosong.)
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "";

// [DIUBAH] Sebelumnya konstanta lokal terpisah di sini (gampang tidak
// sinkron dengan salinan yang sama di ImportRekeningKoranModal.tsx begitu
// backend pindah host/port -- itu penyebab bug "Failed to fetch" di tab
// Bank Feed). Sekarang satu sumber kebenaran di src/lib/backendUrl.ts,
// dipakai KHUSUS untuk upload file besar (rekening koran PDF/Excel,
// Bank Feed) yang butuh waktu proses lama, langsung ke FastAPI (bukan
// lewat proxy Next.js next.config.mjs) supaya tidak kena timeout
// proxy/serverless. Dipakai importBankFeed() di bawah.

const TOKEN_STORAGE_KEY = "gouf_auth_token";
let _token = null;

function tokenTersimpan() {
  if (_token) return _token;
  if (typeof window === "undefined") return null;
  const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
  if (stored) _token = stored;
  return _token;
}

export function simpanToken(token) {
  _token = token || null;
  if (typeof window !== "undefined") {
    if (_token) window.localStorage.setItem(TOKEN_STORAGE_KEY, _token);
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function ambilToken() {
  return tokenTersimpan();
}

export function hapusToken() {
  simpanToken(null);
}

export async function login(username, password) {
  const form = new FormData();
  form.append("username", username);
  form.append("password", password);
  const res = await fetch(`${API_BASE_URL}/api/login`, { method: "POST", body: form });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `Login gagal (${res.status})`);
  }
  const data = await res.json();
  simpanToken(data.token);
  if (typeof window !== "undefined") {
    window.localStorage.setItem("gouf_auth_user", JSON.stringify({
      username: data.username, role: data.role, nama: data.nama,
    }));
  }
  return data;
}

export function logout() {
  hapusToken();
  if (typeof window !== "undefined") {
    window.localStorage.removeItem("gouf_auth_user");
    window.location.assign("/login");
  }
}

// [BARU] Cek status provider AI (DeepSeek/Groq utk chat, Claude/Groq utk
// kategorisasi) lewat GET /api/health. Sengaja TIDAK lewat request() di
// bawah -- endpoint ini publik (tidak butuh JWT, lihat main.py::health()),
// jadi harus tetap bisa dipanggil walau user belum login / token belum
// terpasang (request() akan menolak mengirim kalau _token masih null).
export async function ambilStatusAI() {
  const res = await fetch(`${API_BASE_URL}/api/health`);
  if (!res.ok) {
    throw new Error(`Gagal mengambil status AI (${res.status})`);
  }
  return res.json(); // { status, ai_aktif, claude_aktif, database_aktif }
}

// [BARU] Endpoint /api/v1/management/... (documents_v1.py/reports_v1.py)
// membungkus response dengan amplop standar
// {status,message,data,errors} (lihat modules/api_response.py) --
// BEDA dari endpoint /api/v1/... lain yang sudah ada (getDocuments,
// finance/*, dst) yang balikin bentuk bebas langsung. request() di atas
// tidak cocok dipakai apa adanya karena pesan error dari gagal() ada di
// field "message", bukan "detail" seperti error FastAPI biasa -- kalau
// dipaksa pakai request(), pesan spesifik (mis. "Status tidak dikenal")
// akan hilang, jadi generic "Request gagal (422)". requestEnvelope()
// di bawah ini yang bongkar amplopnya: throw pakai body.message kalau
// gagal, return body.data kalau sukses.
async function requestEnvelope(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  const body = await res.json().catch(() => ({}));
  if (!res.ok || body.status === "error") {
    if (res.status === 401 && typeof window !== "undefined") {
      hapusToken();
      if (window.location.pathname !== "/login") {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.assign(`/login?next=${next}`);
      }
    }
    throw new Error(body.message || `Request gagal (${res.status})`);
  }
  return body.data;
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  // [UBAH -- login dihilangkan] Sebelumnya di sini ada pengecekan: kalau
  // `_token` belum terpasang (path selain "/api/login"), request TIDAK
  // dikirim sama sekali -- langsung throw "Belum login" di sisi frontend.
  // Itu masuk akal SELAMA ada alur login yang pada akhirnya mengisi
  // `_token`. Sekarang tidak ada lagi alur login sama sekali (lihat
  // ZafebAIChat.jsx/ClientContext.jsx) -- `_token` memang SENGAJA tidak
  // pernah terisi, jadi pengecekan lama itu akan membuat SEMUA request
  // gagal di awal tanpa pernah benar-benar sampai ke backend.
  //
  // Sekarang: header Authorization cuma ditambahkan KALAU ada token
  // (mis. suatu saat dipasang manual/lewat cara lain) -- kalau tidak,
  // request tetap dikirim apa adanya tanpa header itu. Backend
  // (modules/auth.py::get_current_user) sudah disesuaikan untuk
  // meloloskan request tanpa header Authorization ini.
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  // options.signal (AbortSignal) diteruskan apa adanya lewat spread ...options
  // -- lihat prosesFileBatch() untuk pemakaian dari tombol "Stop".
  const res = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    if (res.status === 401 && typeof window !== "undefined") {
      hapusToken();
      if (window.location.pathname !== "/login") {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.assign(`/login?next=${next}`);
      }
    }
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }
  return res.json();
}

// ------------------------------------------------------------
// Dokumen (bungkus endpoint di main.py)
// ------------------------------------------------------------
export async function daftarJenisDokumen() {
  return request("/api/jenis-dokumen");
}

export async function deteksiFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  return request("/api/deteksi-file", { method: "POST", body: formData });
}

/**
 * [FIX] Sebelumnya jenisDokumen & clientId dikirim lewat QUERY STRING
 * ("?jenis_dokumen=...&client_id=..."), padahal endpoint /api/proses-file
 * di backend membaca field ini lewat `Form(None)` (main.py) -- yaitu HANYA
 * dari body multipart/form-data, BUKAN dari query string. Akibatnya
 * client_id selalu kebaca None di backend, hasil proses TIDAK PERNAH
 * benar-benar tersimpan ke riwayat client manapun -- padahal tidak ada
 * error yang kelihatan sama sekali di frontend (request tetap sukses,
 * cuma diam-diam tidak tersimpan). Sekarang keduanya ikut dimasukkan ke
 * FormData yang sama dengan file, konsisten dengan cara backend
 * membacanya.
 */
export async function prosesFile(file, jenisDokumen /* optional */, clientId /* optional */) {
  const formData = new FormData();
  formData.append("file", file);
  if (jenisDokumen) formData.append("jenis_dokumen", jenisDokumen);
  if (clientId) formData.append("client_id", clientId);
  return request(`/api/proses-file`, { method: "POST", body: formData });
}

/**
 * prosesFileStream -- async generator versi SSE dari prosesFile(), dipanggil
 * ke POST /api/proses-file/stream (lihat main.py). Yield satu OBJEK EVENT
 * tiap kali backend melapor progress, bukan cuma teks -- bentuknya:
 *
 *   { type: "progress", step: "rekening_koran", label: "Rekening Koran (Bank Statement)",
 *     status: "processing" | "done" | "skip" | "error", pesan?: string }
 *   { type: "result", nama_file, hasil, tidak_terdeteksi, pesan?, detail_error?, kertas_kerja? }
 *   { type: "error", pesan: string }
 *
 * Event terakhir SEBELUM selesai selalu "result" (skema identik dgn
 * response prosesFile() biasa) atau "error" (gagal total).
 *
 * [BARU] Kalau file yang diupload adalah PDF DAN clientId diisi, backend
 * TIDAK memproses lewat jalur "deteksi 15 jenis dokumen + auto laporan
 * 18-sheet" seperti biasa -- PDF diasumsikan rekening koran & langsung
 * dirutekan ke kertas_kerja.generate_kertas_kerja() (lihat main.py::
 * proses_file_stream). Event "result" untuk kasus ini TIDAK punya field
 * "hasil" yang berisi (selalu {}), tapi punya field "kertas_kerja" berisi
 * {client_id, tahun, nama_file, file_base64, ringkasan, peringatan} --
 * skema PERSIS sama dengan event "result" generateKertasKerjaStream() di
 * bawah, jadi bisa langsung dirender/didownload lewat unduhFileBase64()
 * yang sama, tanpa logic decode baru.
 *
 * Sengaja TIDAK pakai EventSource bawaan (sama alasan dgn chatStream()
 * di atas: EventSource cuma bisa GET & tidak bisa kirim header
 * Authorization) -- dipakai fetch + ReadableStream manual, SSE di-parse
 * sendiri baris per baris.
 *
 * Pemakaian:
 *   for await (const event of api.prosesFileStream(file, undefined, clientId)) {
 *     if (event.type === "progress") { ...update UI langkah... }
 *     if (event.type === "result") { ...hasil final, sama spt prosesFile()... }
 *     if (event.type === "error") { ...tampilkan error... }
 *   }
 *
 * @param {File} file
 * @param {string} [jenisDokumen] -- opsional, paksa jenis dokumen tertentu
 * @param {number|string|null} [clientId] -- opsional
 */
export async function* prosesFileStream(file, jenisDokumen /* optional */, clientId /* optional */) {
  const headers = {};
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const formData = new FormData();
  formData.append("file", file);
  if (jenisDokumen) formData.append("jenis_dokumen", jenisDokumen);
  if (clientId) formData.append("client_id", clientId);

  const res = await fetch(`${API_BASE_URL}/api/proses-file/stream`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let batasEvent;
    while ((batasEvent = buffer.indexOf("\n\n")) !== -1) {
      const eventMentah = buffer.slice(0, batasEvent);
      buffer = buffer.slice(batasEvent + 2);

      const baris = eventMentah.split("\n").find((l) => l.startsWith("data: "));
      if (!baris) continue;
      const isiData = baris.slice("data: ".length).trim();

      if (isiData === "[DONE]") return;

      let data;
      try {
        data = JSON.parse(isiData);
      } catch {
        continue; // baris tidak valid JSON, lewati
      }

      yield data;
    }
  }
}

/**
 * [BARU] Upload BANYAK file sekaligus dalam SATU request, dibungkus dari
 * POST /api/client/{client_id}/proses-file-batch (lihat main.py) -- endpoint
 * ini sudah lama ada di backend tapi belum pernah dipanggil dari frontend;
 * sebelumnya ChatPage.jsx me-loop file satu-satu lewat prosesFileStream(),
 * jadi TIDAK PERNAH ada "rencana" gabungan ataupun cross-matching lintas
 * file (mis. Rekening Koran <-> Buku Bantu Piutang) yang sebenarnya sudah
 * diimplementasikan di backend.
 *
 * Beda dari prosesFileStream(): TIDAK streaming (SSE) -- satu Promise yang
 * resolve setelah SEMUA file selesai diproses backend (deteksi -> susun
 * rencana -> proses tiap file sesuai urutan rencana -> cross-matching).
 * Response-nya:
 *   {
 *     jumlah_file: number,
 *     rencana: [{ urutan, nama_file, jenis_terdeteksi: string[], alasan }],
 *     hasil_per_file: [{ nama_file, urutan, hasil?, tidak_terdeteksi?, pesan?, error? }],
 *     cross_matching: { dilakukan: bool, jumlah_baris_bank_cocok_ke_piutang? } | null,
 *     laporan_18_sheet: [{ status, tahun?, nama_file?, file_base64?, pesan? }],
 *     kertas_kerja: { status: "berhasil"|"gagal", client_id, tahun, nama_file, file_base64, ringkasan, peringatan } | null,
 *   }
 *
 * [BARU] Semua file .pdf dalam batch ini DIPISAH otomatis oleh backend
 * SEBELUM tahap deteksi/rencana (rencana & hasil_per_file di atas jadi
 * HANYA berisi file non-PDF) -- PDF-PDF itu digabung jadi SATU working
 * paper lewat kertas_kerja.generate_kertas_kerja(), hasilnya ada di field
 * "kertas_kerja" (skema sama dengan event "result" generateKertasKerjaStream(),
 * bisa langsung dirender/didownload lewat unduhFileBase64()). Kalau SEMUA
 * file dalam batch adalah PDF, rencana/hasil_per_file/cross_matching/
 * laporan_18_sheet akan kosong/null, hanya "kertas_kerja" yang terisi.
 *
 * client_id WAJIB (path param di backend) -- endpoint ini tidak punya versi
 * "tanpa client" seperti prosesFile()/prosesFileStream(), karena hasilnya
 * perlu tersimpan ke riwayat client supaya jurnal_posting & laporan
 * keuangan yang di-generate belakangan tahu ini data milik siapa.
 *
 * @param {File[]} files
 * @param {number|string} clientId -- wajib
 * @param {string} [jenisDokumen] -- opsional, paksa SEMUA file di batch ini
 *   diproses sebagai satu jenis dokumen tertentu (biasanya dikosongkan --
 *   biarkan backend mendeteksi jenis tiap file sendiri-sendiri)
 * @param {boolean} [konfirmasiDuplikat=false] -- true kalau user sudah
 *   diberi tahu ada potensi duplikat/revisi (dari upload sebelumnya) dan
 *   memilih tetap lanjutkan semua baris apa adanya
 * @param {AbortSignal} [signal] -- [BARU] opsional, dari AbortController --
 *   dipakai tombol "Stop" untuk membatalkan batch ini di tengah jalan.
 * @param {boolean} [pakaiAi=false] -- [BARU -- PARITAS KECEPATAN] Toggle
 *   kategorisasi AI (Groq) untuk baris yang tidak kecocokan pola/kata
 *   kunci COA. Default false, SAMA seperti default upload di halaman
 *   Transaksi (ImportRekeningKoranModal.tsx) -- sebelumnya endpoint ini
 *   diam-diam selalu pakai_ai=True karena parameter ini tidak pernah
 *   dikirim sama sekali, jadi upload lewat chat jauh lebih lambat dari
 *   upload lewat halaman Transaksi untuk data yang sama.
 * @param {boolean} [autoGenerateLaporan=false] -- [BARU -- PARITAS
 *   KECEPATAN] Toggle auto-generate laporan 18-sheet penuh (termasuk
 *   sub-tahap narasi_ai yang manggil Claude API lagi) di akhir batch ini.
 *   Default false -- sebelumnya SELALU jalan otomatis di setiap upload,
 *   ini paling berat dari seluruh tahap batch. Laporan tetap bisa dibuat
 *   kapan saja lewat panel "Buat Laporan Keuangan Lengkap (18 Sheet)".
 */
export async function prosesFileBatch(files, clientId, jenisDokumen /* optional */, konfirmasiDuplikat = false, signal = undefined, pakaiAi = false, autoGenerateLaporan = false) {
  const formData = new FormData();
  for (const file of files) formData.append("files", file);
  if (jenisDokumen) formData.append("jenis_dokumen", jenisDokumen);
  formData.append("konfirmasi_duplikat", konfirmasiDuplikat ? "true" : "false");
  formData.append("pakai_ai", pakaiAi ? "true" : "false");
  formData.append("auto_generate_laporan", autoGenerateLaporan ? "true" : "false");
  return request(`/api/client/${clientId}/proses-file-batch`, { method: "POST", body: formData, signal });
}

/**
 * prosesFileBatchStream -- [BARU] versi streaming (SSE) dari
 * prosesFileBatch() -- lihat main.py::proses_file_batch_stream. Yield
 * event SETIAP tahap, mulai dari file yang BARU DITERIMA dari user
 * sampai ke sub-tahap internal generate laporan 18-sheet, PERSIS pola
 * generateKertasKerjaStream() di bawah (raw event object, tidak
 * dibungkus ulang -- ProcessingSteps.jsx sudah paham bentuk
 * {step, label, status, pesan} apa adanya).
 *
 * Event yang di-yield:
 *   { type: "progress", step: string, label: string, status: "processing"|"done"|"skip"|"error", pesan?: string }
 *   { type: "result", jumlah_file, rencana, hasil_per_file, cross_matching, laporan_18_sheet, kertas_kerja }
 *   { type: "error", pesan: string }
 *
 * Daftar "step" yang akan muncul (urut): "baca_file" -> "kertas_kerja"
 * (kalau ada PDF) -> "deteksi" -> "rencana" -> "eksekusi:<nama_file>"
 * (satu per file) -> "cross_matching" (kalau relevan) ->
 * "18sheet:<sub_step>" (banyak, satu per sub-tahap penyusunan laporan
 * 18-sheet -- lihat docstring proses_file_batch_stream di main.py utk
 * daftar lengkap sub_step-nya).
 *
 * Pemakaian:
 *   for await (const evt of api.prosesFileBatchStream(files, clientId)) {
 *     if (evt.type === "progress") { ...update daftar step... }
 *     if (evt.type === "result") { ...hasil final (sama dgn prosesFileBatch)... }
 *     if (evt.type === "error") { ...tampilkan error... }
 *   }
 *
 * @param {File[]} files
 * @param {number|string} clientId -- wajib
 * @param {string} [jenisDokumen] -- opsional, sama seperti prosesFileBatch
 * @param {boolean} [konfirmasiDuplikat=false]
 * @param {AbortSignal} [signal] -- opsional, dari AbortController (tombol "Stop")
 * @param {boolean} [pakaiAi=false] -- [BARU -- PARITAS KECEPATAN] sama
 *   seperti prosesFileBatch(), lihat docstring-nya di atas.
 * @param {boolean} [autoGenerateLaporan=false] -- [BARU -- PARITAS
 *   KECEPATAN] sama seperti prosesFileBatch(), lihat docstring-nya di atas.
 */
export async function* prosesFileBatchStream(files, clientId, jenisDokumen /* optional */, konfirmasiDuplikat = false, signal = undefined, pakaiAi = false, autoGenerateLaporan = false) {
  const headers = {};
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const formData = new FormData();
  for (const file of files) formData.append("files", file);
  if (jenisDokumen) formData.append("jenis_dokumen", jenisDokumen);
  formData.append("konfirmasi_duplikat", konfirmasiDuplikat ? "true" : "false");
  formData.append("pakai_ai", pakaiAi ? "true" : "false");
  formData.append("auto_generate_laporan", autoGenerateLaporan ? "true" : "false");

  const res = await fetch(`${API_BASE_URL}/api/client/${clientId}/proses-file-batch/stream`, {
    method: "POST",
    headers,
    signal,
    body: formData,
  });

  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let batasEvent;
    while ((batasEvent = buffer.indexOf("\n\n")) !== -1) {
      const eventMentah = buffer.slice(0, batasEvent);
      buffer = buffer.slice(batasEvent + 2);

      const baris = eventMentah.split("\n").find((l) => l.startsWith("data: "));
      if (!baris) continue;
      const isiData = baris.slice("data: ".length).trim();

      if (isiData === "[DONE]") return;

      let data;
      try {
        data = JSON.parse(isiData);
      } catch {
        continue; // baris tidak valid JSON, lewati
      }

      yield data;
    }
  }
}

export async function prosesDanBuatExcel(file, jenisDokumen /* optional */) {
  const formData = new FormData();
  formData.append("file", file);
  const query = jenisDokumen ? `?jenis_dokumen=${encodeURIComponent(jenisDokumen)}` : "";
  return request(`/api/proses-dan-buat-excel${query}`, { method: "POST", body: formData });
}

export function urlUnduhHasil(namaFile) {
  return `${API_BASE_URL}/api/unduh/${namaFile}`;
}

/**
 * chatStream -- async generator yang manggil POST /api/chat/stream dan
 * yield EVENT BERSTRUKTUR (bukan cuma string lagi) supaya frontend bisa
 * bedakan token jawaban dari langkah proses AI ("Membaca pola transaksi",
 * "Menyusun jawaban", dst) -- pola transparansi step-by-step ala Claude
 * Code, sama seperti ProcessingSteps.jsx yang dipakai untuk upload file.
 *
 * [BARU -- BENTUK YIELD BERUBAH] Sebelumnya generator ini yield STRING
 * (potongan teks jawaban) langsung. Sekarang yield OBJECT dengan salah
 * satu bentuk:
 *   - { type: "delta", text: string } -- potongan teks jawaban AI,
 *     pengganti string biasa dulu.
 *   - { type: "step", step: string, label: string, status: "processing"|"done" }
 *     -- satu langkah proses backend (lihat main.py::chat_stream,
 *     event "progress" dari _format_sse_progress()). `step` adalah id
 *     stabil per langkah (mis. "konteks", "susun_prompt", "jawab"),
 *     `label` teks bebas yang ditentukan backend (bisa diganti kapan
 *     saja tanpa ubah kode frontend), `status` menandai langkah baru
 *     mulai atau baru selesai.
 * PEMANGGIL LAMA yang masih mengharapkan string harus disesuaikan --
 * lihat ChatPage.jsx::kirimPesan untuk contoh konsumsi yang benar.
 *
 * [FIX] Sengaja TIDAK pakai `EventSource` bawaan browser: EventSource cuma
 * bisa GET dan tidak bisa kirim header custom seperti "Authorization", jadi
 * token JWT tidak akan pernah terkirim ke endpoint ini kalau pakai
 * EventSource. Di sini dipakai fetch + ReadableStream manual supaya header
 * Authorization tetap ikut terkirim, lalu SSE ("data: ...\n\n") di-parse
 * sendiri baris per baris.
 *
 * Pemakaian:
 *   for await (const evt of api.chatStream(pesan, riwayat)) {
 *     if (evt.type === "delta") teksLengkap += evt.text;
 *     else if (evt.type === "step") { ...update daftar step... }
 *   }
 *
 * @param {string} pesan
 * @param {{role: string, content: string}[]} riwayat
 * @param {string[]} ringkasanData -- ringkasan singkat data yang sudah diproses di obrolan ini
 * @param {number|string|null} clientId -- opsional, dipakai backend ambil jumlah pola/temuan milik client ini
 * @param {number|string|null} percakapanId -- [BARU] opsional, id dari POST /api/percakapan.
 *   Kalau diisi, backend akan menyimpan pesan user & balasan AI permanen ke
 *   tabel percakapan/pesan_chat (lihat api.buatPercakapan/daftarPercakapan/
 *   pesanPercakapan), dan auto-generate judul percakapan dari pesan pertama.
 * @param {AbortSignal} [signal] -- [BARU] opsional, dari AbortController --
 *   dipakai tombol "Stop" (lihat ChatPage.jsx::handleStop) untuk membatalkan
 *   request ini di tengah jalan. Kalau di-abort, fetch() di bawah akan
 *   reject dengan DOMException bernama "AbortError" -- pemanggil (ChatPage)
 *   yang menangkap & menampilkannya secara khusus, bukan sebagai error biasa.
 */
/**
 * ttsAudio -- minta audio MP3 (Azure neural TTS) dari backend. Return Blob.
 * Lempar Error dengan properti .status (503 = Azure belum dikonfigurasi).
 */
/**
 * @param {string} teks
 * @param {AbortSignal} [signal]
 * @param {string} [bahasa] "id" (default) atau "en" -- bahasa suara
 * @param {string} [agen] [BARU -- AGENTIC AI] "neo" (default) | "atlas" | "zeno" -- pemilik suara
 */
export async function ttsAudio(teks, signal = undefined, bahasa = "id", agen = "neo") {
  const headers = { "Content-Type": "application/json" };
  const token = tokenTersimpan();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE_URL}/api/tts`, {
    method: "POST",
    headers,
    signal,
    body: JSON.stringify({ teks, bahasa, agen }),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    const err = new Error(detail.detail || `TTS gagal (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return await res.blob();
}

/**
 * ttsStream -- [BARU] audio Gemini STREAMING dari backend (POST /api/tts/stream).
 * Isi respons = PCM mentah 16-bit little-endian, 24 kHz, mono, dikirim bertahap. Backend baru mengirim header
 * setelah audio pertama siap, jadi kalau fungsi ini mengembalikan hasil, audio sudah mulai datang.
 * Return ReadableStreamDefaultReader<Uint8Array>. Gagal -> Error dengan properti .status (404/405 = backend belum punya endpoint ini).
 * @param {string} teks
 * @param {AbortSignal} [signal]
 * @param {string} [bahasa] "id" (default) atau "en"
 * @param {string} [agen] [BARU -- AGENTIC AI] "neo" (default) | "atlas" | "zeno" -- pemilik suara
 */
export async function ttsStream(teks, signal = undefined, bahasa = "id", agen = "neo") {
  const headers = { "Content-Type": "application/json" };
  const token = tokenTersimpan();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE_URL}/api/tts/stream`, {
    method: "POST",
    headers,
    signal,
    body: JSON.stringify({ teks, bahasa, agen }),
  });
  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    const err = new Error(detail.detail || `TTS stream gagal (${res.status})`);
    err.status = res.status || 502;
    throw err;
  }
  return res.body.getReader();
}

/**
 * tentukanClientSuara -- CADANGAN LLM untuk perintah suara "ganti client" yang tidak tertangkap parser lokal
 * (lihat src/lib/gantiClientSuara.ts). Backend hanya boleh memilih satu kode dari `daftar`.
 * Gagal / timeout / bukan perintah ganti client -> mengembalikan { intent: "bukan", kode: null } (TIDAK melempar),
 * supaya VoiceAssistant tinggal lanjut menjawab seperti biasa.
 * @param {string} ucapan
 * @param {{kode: string, nama: string}[]} daftar
 * @param {string|null} aktif -- kode client yang sedang aktif
 * @param {AbortSignal} [signal]
 * @returns {Promise<{intent: "ganti_client"|"bukan", kode: string|null}>}
 */
export async function tentukanClientSuara(ucapan, daftar, aktif = null, signal = undefined) {
  const bukan = { intent: "bukan", kode: null };
  const ctrl = new AbortController();
  const batas = setTimeout(() => ctrl.abort(), 6000); // jangan bikin Neo diam terlalu lama
  const teruskan = () => ctrl.abort();
  if (signal) { if (signal.aborted) ctrl.abort(); else signal.addEventListener("abort", teruskan, { once: true }); }
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}/api/voice/client-intent`, {
      method: "POST",
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({ ucapan, daftar, aktif }),
    });
    if (!res.ok) return bukan;
    const data = await res.json().catch(() => null);
    if (data && data.intent === "ganti_client" && typeof data.kode === "string") return { intent: "ganti_client", kode: data.kode };
    return bukan;
  } catch {
    return bukan;
  } finally {
    clearTimeout(batas);
    if (signal) signal.removeEventListener("abort", teruskan);
  }
}

/**
 * [BARU] Profil wajah (untuk sapaan Neo) disimpan di DATABASE per pengguna: /api/wajah/...
 * Semua fungsi TIDAK melempar: gagal -> null / false (Neo menyapa seperti biasa).
 */
async function _wajahFetch(metode, path, body) {
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}${path}`, { method: metode, headers, body: body ? JSON.stringify(body) : undefined });
    if (!res.ok) return null;
    return await res.json().catch(() => null);
  } catch {
    return null;
  }
}
/** @returns {Promise<{ada: boolean, nama: string|null}|null>} */
export const wajahStatus = () => _wajahFetch("GET", "/api/wajah/status");
/** @returns {Promise<boolean>} */
export const wajahSimpan = async (nama, embeddings) => !!(await _wajahFetch("PUT", "/api/wajah/profil", { nama, embeddings }))?.ok;
/** @returns {Promise<{dikenali: boolean, nama: string|null}|null>} */
export const wajahCocokkan = (embedding) => _wajahFetch("POST", "/api/wajah/cocokkan", { embedding });
/** @returns {Promise<boolean>} */
export const wajahHapus = async () => !!(await _wajahFetch("DELETE", "/api/wajah/profil"))?.ok;

/**
 * [BARU] analisaWajah -- analisis deskriptif wajah dari 1 foto kamera (POST /api/voice/analisa-wajah). Dijalankan di latar
 * belakang saat Neo menyapa. Gagal / timeout -> "" (TIDAK melempar).
 * @param {string} gambarBase64 -- JPEG base64 tanpa prefix data:
 * @param {AbortSignal} [signal]
 * @returns {Promise<string>}
 */
export async function analisaWajah(gambarBase64, signal = undefined) {
  const ctrl = new AbortController();
  const batas = setTimeout(() => ctrl.abort(), 20000);
  const teruskan = () => ctrl.abort();
  if (signal) { if (signal.aborted) ctrl.abort(); else signal.addEventListener("abort", teruskan, { once: true }); }
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}/api/voice/analisa-wajah`, {
      method: "POST",
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({ gambar_kamera: gambarBase64 }),
    });
    if (!res.ok) return "";
    const d = await res.json().catch(() => null);
    return d && typeof d.analisa === "string" ? d.analisa : "";
  } catch {
    return "";
  } finally {
    clearTimeout(batas);
    if (signal) signal.removeEventListener("abort", teruskan);
  }
}

/**
 * [BARU] Penilai maksud "berhenti": apakah ucapan pengguna meminta Neo berhenti bicara? (POST /api/voice/stop-intent)
 * Dipanggil HANYA saat Neo sedang bicara dan regex lokal (hentikanSuara.ts) tidak mengenali ucapannya.
 * Gagal / timeout -> null (TIDAK melempar): Neo tidak berhenti, seperti perilaku lama.
 * @param {string} ucapan
 * @param {string} [neoTerakhir] -- potongan terakhir ucapan Neo (konteks)
 * @param {AbortSignal} [signal]
 * @returns {Promise<{maksud: "berhenti"|"berhenti_lalu_minta"|"lanjut"|"abaikan", sisa: string, yakin: number}|null>}
 */
export async function stopIntent(ucapan, neoTerakhir = "", signal = undefined) {
  const ctrl = new AbortController();
  const batas = setTimeout(() => ctrl.abort(), 4500);
  const teruskan = () => ctrl.abort();
  if (signal) { if (signal.aborted) ctrl.abort(); else signal.addEventListener("abort", teruskan, { once: true }); }
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}/api/voice/stop-intent`, {
      method: "POST",
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({ ucapan, neo_terakhir: neoTerakhir }),
    });
    if (!res.ok) return null;
    const d = await res.json().catch(() => null);
    if (!d || !["berhenti", "berhenti_lalu_minta", "lanjut", "abaikan"].includes(d.maksud)) return null;
    return { maksud: d.maksud, sisa: typeof d.sisa === "string" ? d.sisa : "", yakin: Number(d.yakin) || 0 };
  } catch {
    return null;
  } finally {
    clearTimeout(batas);
    if (signal) signal.removeEventListener("abort", teruskan);
  }
}

/**
 * [BARU] Penilai maksud sapaan di halaman Agentic AI (POST /api/voice/sapaan-intent).
 * Dipanggil HANYA bila parser lokal (sapaanAgen.ts) ragu. Gagal / timeout -> null (TIDAK melempar): ucapan diproses alur lama.
 * @param {string} ucapan
 * @param {AbortSignal} [signal]
 * @returns {Promise<{jenis: "sapaan"|"cek_hadir"|"panggil"|"bukan", kepada: string[], gaya: string, basa: string|null, waktu: string|null, islam: boolean, yakin: number}|null>}
 */
export async function sapaanIntent(ucapan, signal = undefined) {
  const ctrl = new AbortController();
  const batas = setTimeout(() => ctrl.abort(), 3500);
  const teruskan = () => ctrl.abort();
  if (signal) { if (signal.aborted) ctrl.abort(); else signal.addEventListener("abort", teruskan, { once: true }); }
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}/api/voice/sapaan-intent`, {
      method: "POST",
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({ ucapan }),
    });
    if (!res.ok) return null;
    const d = await res.json().catch(() => null);
    if (!d || !["sapaan", "cek_hadir", "panggil", "bukan"].includes(d.jenis)) return null;
    return {
      jenis: d.jenis,
      kepada: Array.isArray(d.kepada) ? d.kepada.map(String) : [],
      gaya: typeof d.gaya === "string" ? d.gaya : "netral",
      basa: typeof d.basa === "string" ? d.basa : null,
      waktu: typeof d.waktu === "string" ? d.waktu : null,
      islam: !!d.islam,
      yakin: Number(d.yakin) || 0,
    };
  } catch {
    return null;
  } finally {
    clearTimeout(batas);
    if (signal) signal.removeEventListener("abort", teruskan);
  }
}

/**
 * [BARU] Penilai maksud "pindah halaman/tab": apakah ucapan ini minta membuka salah satu kandidat? (POST /api/voice/nav-intent)
 * Dipanggil HANYA bila aturan lokal (navigasiSuara.ts) ragu DAN ada kandidat tujuan yang disebut di ucapan.
 * Gagal / timeout -> null (TIDAK melempar): Neo tidak pindah, ucapan dijawab AI biasa.
 * @param {string} ucapan
 * @param {{id: string, nama: string}[]} kandidat
 * @param {string} [halamanSekarang]
 * @param {string} [neoTerakhir]
 * @param {AbortSignal} [signal]
 * @returns {Promise<{maksud: "buka"|"bukan"|"batal", tujuan: string, yakin: number}|null>}
 */
export async function navIntent(ucapan, kandidat, halamanSekarang = "", neoTerakhir = "", signal = undefined) {
  const ctrl = new AbortController();
  const batas = setTimeout(() => ctrl.abort(), 4500);
  const teruskan = () => ctrl.abort();
  if (signal) { if (signal.aborted) ctrl.abort(); else signal.addEventListener("abort", teruskan, { once: true }); }
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}/api/voice/nav-intent`, {
      method: "POST",
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({ ucapan, kandidat, halaman_sekarang: halamanSekarang, neo_terakhir: neoTerakhir }),
    });
    if (!res.ok) return null;
    const d = await res.json().catch(() => null);
    if (!d || !["buka", "bukan", "batal"].includes(d.maksud)) return null;
    return { maksud: d.maksud, tujuan: typeof d.tujuan === "string" ? d.tujuan : "", yakin: Number(d.yakin) || 0 };
  } catch {
    return null;
  } finally {
    clearTimeout(batas);
    if (signal) signal.removeEventListener("abort", teruskan);
  }
}

/**
 * @param {string} pesan
 * @param {{role: string, content: string}[]} [riwayat]
 * @param {string[]} [ringkasanData]
 * @param {number|string|null} [clientId]
 * @param {number|string|null} [percakapanId]
 * @param {AbortSignal} [signal]
 * @param {{modeSuara?: boolean, pesanAsli?: string, sesiId?: string, konteksLayar?: string, gambarKamera?: string, analisaWajah?: string, tanpaStream?: boolean, agen?: string}} [opsi]
 */
export async function* chatStream(pesan, riwayat = [], ringkasanData = [], clientId = null, percakapanId = null, signal = undefined, opsi = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  // [BARU] Mode NON-STREAMING untuk tunnel yang tidak mendukung SSE
  // (Cloudflare Quick Tunnel / *.trycloudflare.com). Di mode ini backend
  // mengirim jawaban utuh sebagai satu JSON, bukan stream token. Aktif otomatis
  // kalau halaman dibuka lewat trycloudflare.com, atau paksa dengan
  // NEXT_PUBLIC_CHAT_TANPA_STREAM=1 (atau opsi { tanpaStream: true }).
  const tanpaStream =
    !!(opsi && opsi.tanpaStream) ||
    process.env.NEXT_PUBLIC_CHAT_TANPA_STREAM === "1" ||
    (typeof window !== "undefined" &&
      /\.trycloudflare\.com$/i.test(window.location.hostname));

  const res = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers,
    signal,
    body: JSON.stringify({
      tanpa_stream: tanpaStream,
      pesan,
      riwayat,
      ringkasan_data: ringkasanData,
      client_id: clientId || null,
      percakapan_id: percakapanId || null,
      mode_suara: !!(opsi && opsi.modeSuara), // true = jalur cepat khusus asisten suara
      pesan_asli: (opsi && opsi.pesanAsli) || null, // ucapan user apa adanya -> dipakai memori AI
      sesi_id: (opsi && opsi.sesiId) || null, // id sesi suara -> mengelompokkan percakapan di memori AI
      konteks_layar: (opsi && opsi.konteksLayar) || null, // [BARU] snapshot teks layar (berbagi layar versi teks)
      gambar_kamera: (opsi && opsi.gambarKamera) || null, // [BARU] 1 foto kamera (base64 JPEG) saat pengguna minta Neo melihat
      analisa_wajah: (opsi && opsi.analisaWajah) || null, // [BARU] analisis wajah (teks) dari latar belakang saat sapaan awal
      agen: (opsi && opsi.agen) || null, // [BARU -- AGENTIC AI] "neo" | "atlas" | "zeno" (kosong = Neo, perilaku lama)
      halaman: (opsi && opsi.halaman) || null, // [BARU] path halaman yang sedang dibuka (bubble Zake) -> Zake tahu konteks layar
    }),
  });

  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  // [BARU] Respons non-streaming: satu JSON { jawaban } (atau { error }).
  if (tanpaStream) {
    const hasil = await res.json().catch(() => ({}));
    if (hasil.error) throw new Error(hasil.error);
    if (hasil.jawaban) yield { type: "delta", text: hasil.jawaban };
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // Satu event SSE dipisah baris kosong ganda ("\n\n")
    let batasEvent;
    while ((batasEvent = buffer.indexOf("\n\n")) !== -1) {
      const eventMentah = buffer.slice(0, batasEvent);
      buffer = buffer.slice(batasEvent + 2);

      const baris = eventMentah.split("\n").find((l) => l.startsWith("data: "));
      if (!baris) continue;
      const isiData = baris.slice("data: ".length).trim();

      if (isiData === "[DONE]") return;

      let data;
      try {
        data = JSON.parse(isiData);
      } catch {
        continue; // baris tidak valid JSON, lewati
      }

      if (data.error) throw new Error(data.error);

      // [BARU] Event step/progress dari backend (main.py::chat_stream,
      // dikirim lewat _format_sse_progress) -- punya field "type":
      // "progress" + "step"/"label"/"status". Diteruskan sebagai event
      // { type: "step", ... } supaya pemanggil bisa render daftar
      // langkah proses AI, terpisah dari token jawaban.
      if (data.type === "progress") {
        yield { type: "step", step: data.step, label: data.label, status: data.status };
        continue;
      }

      if (data.delta) yield { type: "delta", text: data.delta };
    }
  }
}

// ------------------------------------------------------------
// [BARU] Riwayat Percakapan (sidebar "Chat History" ala ChatGPT/Claude)
// ------------------------------------------------------------
// Bungkus endpoint di main.py: POST/GET /api/percakapan,
// GET /api/percakapan/{id}/pesan, DELETE /api/percakapan/{id}.

/**
 * daftarPercakapan -- list percakapan milik user yang login, terbaru
 * dulu. Dipakai buat isi daftar riwayat di <Sidebar conversations=.../>.
 *
 * [PENTING] Endpoint GET /api/percakapan di backend di-guard minimal
 * level Supervisor (tahap_3) -- lihat auth.require_level(3) di main.py.
 * User dengan level di bawah itu akan dapat error 403 di sini. Caller
 * WAJIB menangkap error ini & jatuhkan ke daftar kosong, jangan biarkan
 * seluruh halaman chat ikut gagal cuma gara-gara riwayat tidak bisa dimuat.
 */
export async function daftarPercakapan(clientId /* optional */, jalur /* optional: "client" | "esb_account" */) {
  const params = new URLSearchParams();
  if (clientId != null) params.set("client_id", clientId);
  if (jalur) params.set("jalur", jalur);
  const qs = params.toString();
  return request(`/api/percakapan${qs ? `?${qs}` : ""}`);
}

/**
 * buatPercakapan -- mulai sesi percakapan baru, return {id, judul}.
 * Judul sementara "Percakapan Baru" -- backend auto-ganti dari isi pesan
 * pertama begitu chatStream() dipanggil dengan percakapanId hasil ini.
 */
export async function buatPercakapan(clientId /* optional */, judul /* optional */) {
  return request(`/api/percakapan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_id: clientId || null, judul: judul || null }),
  });
}

/** pesanPercakapan -- ambil seluruh isi chat (urut kronologis) dari satu percakapan lama, untuk direstore ke UI saat dipilih dari sidebar. */
export async function pesanPercakapan(percakapanId) {
  return request(`/api/percakapan/${percakapanId}/pesan`);
}

export async function hapusPercakapan(percakapanId) {
  return request(`/api/percakapan/${percakapanId}`, { method: "DELETE" });
}

/**
 * simpanPesanPercakapan -- tambahkan pesan ke percakapan yang sudah ada.
 * Dipakai jalur yang TIDAK lewat chatStream (mis. tanya-jawab gambar), karena
 * chatStream menyimpan pesan otomatis di backend.
 * @param {number|string} percakapanId
 * @param {{role: "user"|"assistant", content: string}[]} pesan
 */
export async function simpanPesanPercakapan(percakapanId, pesan) {
  return request(`/api/percakapan/${percakapanId}/pesan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pesan }),
  });
}

// ------------------------------------------------------------
// Client
// ------------------------------------------------------------
/**
 * [FIX] `tipe` sekarang benar-benar opsional. Sebelumnya, memanggil
 * daftarClient() tanpa argumen mengirim "?tipe=undefined" ke backend
 * (encodeURIComponent(undefined) === "undefined"), bukan mengambil semua
 * client seperti yang dimaksud.
 */
export async function daftarClient(tipe /* optional */) {
  const query = tipe ? `?tipe=${encodeURIComponent(tipe)}` : "";
  return request(`/api/client${query}`);
}

export async function tambahClient(nama, lokasi, tipe) {
  const formData = new FormData();
  formData.append("nama", nama);
  if (lokasi) formData.append("lokasi", lokasi);
  formData.append("tipe", tipe);
  return request("/api/client", { method: "POST", body: formData });
}

export async function riwayatHasilClient(clientId) {
  return request(`/api/client/${clientId}/riwayat`);
}

/**
 * [BARU] Data mentah modul Purchase (vendor, purchase_transaction,
 * purchase_line_items, source_data, purchase_journal_lines, exceptions)
 * untuk satu client. Lihat main.py: GET /api/client/{client_id}/purchase,
 * dipetakan ke tipe frontend oleh
 * src/app/transactions/purchase/purchasebridge.ts.
 */
export async function purchaseDataClient(clientId) {
  return request(`/api/v1/transaction/getPurchase?client_id=${clientId}`);
}

/**
 * [DIUBAH] Data mentah tabel Documents (schema "7_Management",
 * "management_documents") untuk satu client. Lihat main.py:
 * GET /api/v1/management/getDocuments (dulu
 * /api/client/{client_id}/documents), dipetakan ke tipe
 * FinancialDocument frontend oleh
 * src/app/documents/lib/documentsDbBridge.ts.
 */
export async function documentsDataClient(clientId) {
  return request(`/api/v1/management/getDocuments?client_id=${clientId}`);
}

/**
 * [BARU] Data mentah tabel report_registry (schema "7_Management") untuk
 * satu client. Lihat main.py: GET /api/client/{client_id}/reports-registry,
 * digabung ke daftar reports oleh src/app/reports/lib/reportsDbBridge.ts.
 */
export async function reportRegistryClient(clientId) {
  return request(`/api/client/${clientId}/reports-registry`);
}

/**
 * [BARU] Data mentah tabel report_schedule (schema "7_Management") untuk
 * satu client. Lihat main.py: GET /api/client/{client_id}/report-schedule,
 * dipetakan ke tipe ScheduledReport oleh
 * src/app/reports/lib/reportsDbBridge.ts.
 */
export async function reportScheduleClient(clientId) {
  return request(`/api/client/${clientId}/report-schedule`);
}

/**
 * [BARU] Catat dokumen baru (tombol "Upload" di DocumentsPageClient.tsx).
 * Backend: POST /api/v1/management/documents -> dbc.tambah_dokumen().
 * Cuma mencatat METADATA -- file fisik tidak diunggah lewat sini (belum
 * ada integrasi storage). `data.category`/`data.fileFormat` boleh
 * kosong, backend akan fallback ke default (Other/PDF).
 */
export async function tambahDokumen(clientId, data) {
  return requestEnvelope(`/api/v1/management/documents`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_id: clientId,
      name: data.name,
      category: data.category || null,
      file_format: data.fileFormat || null,
      file_size: data.fileSize || null,
      storage_url: data.storageUrl || null,
      tags: data.tags || null,
      related_record: data.relatedRecord || null,
    }),
  });
}

/**
 * [BARU] Upload file dokumen ASLI (disimpan di server, tampil di halaman Documents).
 * Backend: POST /api/v1/management/documents/upload (multipart).
 */
export async function unggahDokumen(clientId, file, category) {
  const form = new FormData();
  form.append("client_id", clientId);
  form.append("file", file);
  if (category) form.append("category", category);
  return requestEnvelope(`/api/v1/management/documents/upload`, { method: "POST", body: form });
}

/**
 * [BARU] Download file asli dokumen. Backend: GET /api/v1/management/documents/{id}/download.
 * Dipakai fetch + blob (bukan link biasa) supaya header Authorization ikut terkirim.
 */
export async function unduhDokumen(clientId, documentId, namaFile) {
  const headers = {};
  const token = tokenTersimpan();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(
    `${API_BASE_URL}/api/v1/management/documents/${documentId}/download?client_id=${clientId}`,
    { headers }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.message || `Download gagal (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = namaFile || "dokumen";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/**
 * [BARU] Ubah status satu dokumen (mis. "Pending Review" -> "Processed").
 * Backend: PATCH /api/v1/management/documents/{id}/status -> dbc.ubah_status_dokumen().
 */
export async function ubahStatusDokumen(clientId, documentId, status) {
  return requestEnvelope(`/api/v1/management/documents/${documentId}/status?client_id=${clientId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}

/**
 * [BARU] Catat laporan baru ke Report Library (tombol "Create Report" di
 * ReportsPageClient.tsx). Backend: POST /api/v1/management/reports/registry
 * -> dbc.tambah_report_registry(). `data.formats` dikirim sebagai array,
 * digabung jadi string dipisah koma di sini (bentuk yang dipahami backend).
 */
export async function tambahReportRegistry(clientId, data) {
  return requestEnvelope(`/api/v1/management/reports/registry`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_id: clientId,
      name: data.name,
      category: data.category,
      description: data.description || null,
      period: data.period || null,
      formats: Array.isArray(data.formats) ? data.formats.join(",") : (data.formats || null),
      tags: Array.isArray(data.tags) ? data.tags.join(",") : (data.tags || null),
    }),
  });
}

/**
 * [BARU] Buat jadwal laporan berkala baru (tombol "Add Schedule" di tab
 * "Report Scheduler"). Backend: POST /api/v1/management/reports/schedule
 * -> dbc.tambah_report_schedule(). `data.recipients` boleh string
 * (dipisah koma, dari form) ATAU array (digabung di sini).
 */
export async function tambahReportSchedule(clientId, data) {
  return requestEnvelope(`/api/v1/management/reports/schedule`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_id: clientId,
      report_name: data.reportName,
      frequency: data.frequency,
      recipients: Array.isArray(data.recipients) ? data.recipients.join(",") : (data.recipients || null),
      format: data.format || null,
      next_run: data.nextRun || null,
    }),
  });
}

/**
 * [BARU] Ubah status jadwal laporan (tombol "Pause"/"Resume"). Backend:
 * PATCH /api/v1/management/reports/schedule/{id}/status
 * -> dbc.ubah_status_report_schedule().
 */
export async function ubahStatusReportSchedule(clientId, scheduleId, status) {
  return requestEnvelope(`/api/v1/management/reports/schedule/${scheduleId}/status?client_id=${clientId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}

/**
 * [BARU] Data mentah modul Account Receivable (ar_customer, ar_invoice,
 * ar_payment, ar_collection_note, schema "3_Financial") untuk satu client.
 * Lihat main.py: GET /api/client/{client_id}/ar, dipetakan ke tipe
 * Invoice/Customer frontend oleh src/app/accounts-receivable/lib/arDbBridge.ts.
 */
export async function arDataClient(clientId) {
  return request(`/api/v1/finance/getReceivable?client_id=${clientId}`);
}

/**
 * [BARU] Catat pembayaran (boleh cicilan) untuk satu invoice AR.
 * Backend: POST /api/client/{id}/ar/payments -> dbc.catat_pembayaran_ar().
 * Nominal yang melebihi sisa tagihan / tanggal tidak valid ditolak backend
 * dengan pesan siap tampil (Error.message berisi pesan itu).
 */
export async function catatPembayaranAr(clientId, invoiceId, paymentDate, amount, method, reference) {
  return request(`/api/v1/finance/addReceivablePayment?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      invoice_id: invoiceId,
      payment_date: paymentDate,
      amount,
      method: method || null,
      reference: reference || null,
    }),
  });
}

/**
 * [BARU] Tambah catatan penagihan. `invoiceId` kosong = catatan level
 * customer. Backend: POST /api/client/{id}/ar/notes -> dbc.tambah_catatan_ar().
 */
export async function tambahCatatanAr(clientId, customerId, content, invoiceId, noteType) {
  return request(`/api/v1/finance/addReceivableNote?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      customer_id: customerId,
      invoice_id: invoiceId || null,
      content,
      note_type: noteType || null,
    }),
  });
}

/**
 * [BARU] Tandai invoice 'Disputed' / 'Written Off', atau hapus penanda
 * (manualStatus = null). Backend: PATCH /api/client/{id}/ar/invoices/{invoiceId}/status.
 */
export async function ubahStatusInvoiceAr(clientId, invoiceId, manualStatus, alasan) {
  return request(`/api/v1/finance/updateReceivableInvoiceStatus?client_id=${clientId}&invoice_id=${invoiceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ manual_status: manualStatus || null, alasan: alasan || null }),
  });
}

/**
 * [BARU] Data mentah modul Account Payable (vendor dari
 * financial_transaction_purchase_vendor, bill dari
 * financial_transaction_purchase_transaction, payment & note dari 2 tabel
 * AP di schema "3_Financial") untuk satu client. Lihat main.py:
 * GET /api/client/{client_id}/ap, dipetakan ke tipe Bill/Vendor frontend
 * oleh src/app/accounts-payable/lib/apDbBridge.ts.
 */
export async function apDataClient(clientId) {
  return request(`/api/v1/finance/getPayable?client_id=${clientId}`);
}

/**
 * [BARU] Catat/jadwalkan pembayaran satu bill/tagihan vendor.
 * Backend: POST /api/client/{id}/ap/payments -> dbc.catat_pembayaran_ap().
 * @param {string} [status] 'Scheduled' | 'Paid' (default) | 'Cancelled'
 */
export async function catatPembayaranAp(clientId, billId, paymentDate, amount, status, method, referenceNo) {
  return request(`/api/v1/finance/addPayablePayment?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      bill_id: billId,
      payment_date: paymentDate,
      amount,
      status: status || "Paid",
      method: method || null,
      reference_no: referenceNo || null,
    }),
  });
}

/**
 * [BARU] Tambah catatan internal AP. `billId` kosong = catatan level
 * vendor. Backend: POST /api/client/{id}/ap/notes -> dbc.tambah_catatan_ap().
 */
export async function tambahCatatanAp(clientId, vendorId, content, billId) {
  return request(`/api/v1/finance/addPayableNote?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ vendor_id: vendorId, bill_id: billId || null, content }),
  });
}

/**
 * [BARU] Tandai bill 'Disputed' / 'On Hold', atau hapus penanda
 * (manualStatus = null). Backend: PATCH /api/client/{id}/ap/bills/{billId}/status.
 */
export async function ubahStatusBillAp(clientId, billId, manualStatus, alasan) {
  return request(`/api/v1/finance/updatePayableBillStatus?client_id=${clientId}&bill_id=${billId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ manual_status: manualStatus || null, alasan: alasan || null }),
  });
}

/**
 * [BARU] Asumsi budget tersimpan client utk 1 tahun (assumption: null kalau
 * belum pernah di-Apply). Backend: GET /api/client/{id}/forecast-assumption.
 */
export async function ambilForecastAssumption(clientId, tahun) {
  const query = tahun ? `?tahun=${tahun}` : "";
  return request(`/api/v1/planning/getForecastAssumption?client_id=${clientId}${query ? `&${query.slice(1)}` : ""}`);
}

/**
 * [BARU] Upsert asumsi budget client (tombol Apply di ForecastAssumptions.tsx).
 * `nilai` object berisi key sesuai kolom tabel forecast_assumption
 * (revenue_growth_pct, cogs_pct, payroll_growth_pct, opex_growth_pct,
 * collection_rate_pct, tax_rate_pct, capex, interest_expense) -- hanya yang
 * diisi yang dikirim. Backend: POST /api/client/{id}/forecast-assumption.
 */
export async function simpanForecastAssumption(clientId, tahun, nilai) {
  return request(`/api/v1/planning/saveForecastAssumption?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tahun: tahun || null, ...nilai }),
  });
}

/**
 * [BARU] Daftar skenario custom tersimpan client utk 1 tahun.
 * Backend: GET /api/client/{id}/scenarios.
 */
export async function daftarScenario(clientId, tahun) {
  const query = tahun ? `?tahun=${tahun}` : "";
  return request(`/api/v1/planning/getScenarios?client_id=${clientId}${query ? `&${query.slice(1)}` : ""}`);
}

/**
 * [BARU] Simpan skenario custom baru (tombol "New Scenario" di
 * ScenarioPlanning.tsx). Backend: POST /api/client/{id}/scenarios.
 */
export async function tambahScenario(clientId, tahun, namaSkenario, nilai = {}) {
  return request(`/api/v1/planning/addScenario?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tahun: tahun || null, nama_skenario: namaSkenario, ...nilai }),
  });
}

/**
 * [BARU] Hapus 1 skenario custom. Backend: DELETE /api/client/{id}/scenarios/{scenarioId}.
 */
export async function hapusScenario(clientId, scenarioId) {
  return request(`/api/v1/planning/deleteScenario?client_id=${clientId}&scenario_id=${scenarioId}`, { method: "DELETE" });
}

/**
 * [BARU] Koreksi fiskal tersimpan (rekonsiliasi akuntansi vs fiskal) --
 * sumber TaxReconciliation.tsx. Backend: GET /api/client/{id}/fiscal-correction.
 */
export async function ambilFiscalCorrection(clientId, tahun) {
  const query = tahun ? `?tahun=${tahun}` : "";
  return request(`/api/v1/planning/getFiscalCorrection?client_id=${clientId}${query ? `&${query.slice(1)}` : ""}`);
}

/**
 * [BARU] Daftar task kepatuhan pajak custom tersimpan (bukan yang
 * auto-generated dari obligasi belum lunas) -- sumber ComplianceTasks.tsx.
 * Backend: GET /api/client/{id}/tax-compliance-tasks.
 */
export async function daftarTaxTasks(clientId) {
  return request(`/api/v1/planning/getTaxComplianceTasks?client_id=${clientId}`);
}

/**
 * [BARU] Tambah 1 task kepatuhan pajak custom (tombol "Add Task" di
 * ComplianceTasks.tsx). Backend: POST /api/client/{id}/tax-compliance-tasks.
 */
export async function tambahTaxTask(clientId, data) {
  return request(`/api/v1/planning/addTaxComplianceTask?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

/**
 * [BARU] Ubah status task kepatuhan pajak custom (klik utk memajukan
 * status). Backend: PATCH /api/client/{id}/tax-compliance-tasks/{taskId}.
 */
export async function ubahStatusTaxTask(clientId, taskId, status) {
  return request(`/api/v1/planning/updateTaxComplianceTaskStatus?client_id=${clientId}&task_id=${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}

/**
 * [BARU] Hapus task kepatuhan pajak custom.
 * Backend: DELETE /api/client/{id}/tax-compliance-tasks/{taskId}.
 */
export async function hapusTaxTask(clientId, taskId) {
  return request(`/api/v1/planning/deleteTaxComplianceTask?client_id=${clientId}&task_id=${taskId}`, { method: "DELETE" });
}

/**
 * [BARU] Ubah status satu transaksi Purchase -- dipakai tombol Submit for
 * Review/Approve/Reject/Post to GL/Return for Correction di halaman
 * Journal Preview. `purchaseRowId` adalah UUID baris (field `id` yang
 * sudah dipetakan purchasebridge.ts), BUKAN kode `purchase_id` (mis.
 * "PUR-2026-09-0001").
 * @param {number|string} clientId
 * @param {string} purchaseRowId
 * @param {string} status
 * @param {string} [alasan]
 */
export async function updatePurchaseStatus(clientId, purchaseRowId, status, alasan) {
  return request(`/api/v1/transaction/updatePurchaseStatus?client_id=${clientId}&purchase_row_id=${purchaseRowId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, alasan }),
  });
}

/**
 * [BARU] Ubah status banyak transaksi Purchase sekaligus -- dipakai tombol
 * "Bulk Approve" di halaman Transaction.
 * @param {number|string} clientId
 * @param {string[]} ids
 * @param {string} targetStatus
 * @param {string} [fromStatus] -- kalau diisi, baris yang statusnya bukan ini dilewati
 */
export async function bulkUpdatePurchaseStatus(clientId, ids, targetStatus, fromStatus) {
  return request(`/api/v1/transaction/bulkUpdatePurchaseStatus?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids, target_status: targetStatus, from_status: fromStatus }),
  });
}

/**
 * [BARU] Ubah status satu exception Purchase -- dipakai tombol Start
 * Review/Flag/Mark Resolved/Begin Correction/Ignore di halaman Exceptions.
 * @param {number|string} clientId
 * @param {string} exceptionId
 * @param {string} exceptionStatus
 */
export async function updatePurchaseExceptionStatus(clientId, exceptionId, exceptionStatus) {
  return request(`/api/v1/transaction/updatePurchaseExceptionStatus?client_id=${clientId}&exception_id=${exceptionId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ exception_status: exceptionStatus }),
  });
}

/**
 * [BARU] Verifikasi/validasi satu baris Source Data -- dipakai tombol
 * Validate/Mark Invalid di tab Source Data. Minimal salah satu dari
 * `status`/`validation` harus diisi. `status` TIDAK BOLEH "Mapped" --
 * nilai itu cuma boleh diset lewat convertSourceDataToTransaction().
 * @param {number|string} clientId
 * @param {string} sourceDataId
 * @param {{ status?: string, validation?: string }} payload
 */
export async function updateSourceDataStatus(clientId, sourceDataId, payload) {
  return request(`/api/v1/transaction/updateSourceDataStatus?client_id=${clientId}&source_data_id=${sourceDataId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/**
 * [BARU] Konversi satu Source Data yang sudah terverifikasi
 * (validation "Valid") menjadi Purchase Transaction baru -- dipakai
 * tombol "Create Transaction" di tab Source Data.
 * @param {number|string} clientId
 * @param {string} sourceDataId
 */
export async function convertSourceDataToTransaction(clientId, sourceDataId) {
  return request(`/api/v1/transaction/convertSourceDataToTransaction?client_id=${clientId}&source_data_id=${sourceDataId}`, {
    method: "POST",
  });
}

/**
 * [BARU] Audit trail (riwayat perubahan) -- siapa mengubah apa kapan,
 * mencakup auto-fix data, perubahan COA, jawaban klarifikasi, posting/
 * tolak jurnal, dan generate laporan keuangan. Lihat main.py:
 * GET /api/client/{client_id}/audit-log.
 */
export async function auditLogClient(clientId, limit = 200) {
  return request(`/api/client/${clientId}/audit-log?limit=${limit}`);
}

/**
 * [DIUBAH] Data mentah modul Audit Center (finding, stage, activity,
 * evidence metadata -- tanpa isi file) untuk satu client, schema
 * "6_Intelligence". Lihat main.py: GET /api/v1/intelligence/getAudit
 * (dulu /api/client/{client_id}/audit), dipetakan ke tipe
 * AuditFinding/Stage/Activity/Evidence oleh src/app/audit/lib/auditBridge.ts.
 */
/** Siapa membuat / memposting Journal Entry apa. Backend: modules/management/audit_center_v1.py */
export async function jejakAuditClient(clientId, limit = 200) {
  return request(`/api/v1/intelligence/getAuditTrail?client_id=${clientId}&limit=${limit}`);
}

export async function auditDataClient(clientId) {
  return request(`/api/v1/intelligence/getAudit?client_id=${clientId}`);
}

/**
 * [DIUBAH] Tambah 1 temuan audit baru (tombol "New Finding" di
 * src/app/audit/page.tsx). Backend: POST
 * /api/v1/intelligence/addAuditFinding (dulu
 * /api/client/{id}/audit/findings).
 */
export async function tambahAuditFinding(clientId, data) {
  return request(`/api/v1/intelligence/addAuditFinding?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

/**
 * [DIUBAH] Ubah field temuan audit (status/risk/root cause/rekomendasi/
 * tanggapan manajemen/dst) -- dipakai tombol Review/Resolve/Escalate
 * di FindingDrawer. Backend: PATCH
 * /api/v1/intelligence/updateAuditFinding (dulu
 * /api/client/{id}/audit/findings/{findingId}).
 */
export async function ubahAuditFinding(clientId, findingId, fields) {
  return request(`/api/v1/intelligence/updateAuditFinding?client_id=${clientId}&finding_id=${findingId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });
}

/**
 * [DIUBAH] Upload 1 file evidence utk 1 temuan (tombol "Add Evidence" di
 * FindingDrawer). Backend: POST
 * /api/v1/intelligence/addAuditEvidence (dulu
 * /api/client/{id}/audit/findings/{findingId}/evidence).
 */
export async function tambahAuditEvidence(clientId, findingId, file) {
  const formData = new FormData();
  formData.append("file", file);
  return request(`/api/v1/intelligence/addAuditEvidence?client_id=${clientId}&finding_id=${findingId}`, {
    method: "POST",
    body: formData,
  });
}

/**
 * [DIUBAH] URL untuk download/lihat 1 file evidence -- dipakai langsung
 * sbg `href` (bukan lewat request(), karena responnya bukan JSON).
 * Backend: GET /api/v1/intelligence/getAuditEvidenceFile (dulu
 * /api/client/{id}/audit/evidence/{evidenceId}/file).
 */
export function auditEvidenceFileUrl(clientId, evidenceId) {
  return `${API_BASE_URL}/api/v1/intelligence/getAuditEvidenceFile?client_id=${clientId}&evidence_id=${evidenceId}`;
}

/**
 * [DIUBAH] Hapus 1 file evidence. Backend: DELETE
 * /api/v1/intelligence/deleteAuditEvidence (dulu
 * /api/client/{id}/audit/evidence/{evidenceId}).
 */
export async function hapusAuditEvidence(clientId, evidenceId) {
  return request(`/api/v1/intelligence/deleteAuditEvidence?client_id=${clientId}&evidence_id=${evidenceId}`, { method: "DELETE" });
}

/**
 * [DIUBAH] Tandai 1 tahapan audit selesai/berjalan -- klik di Audit
 * Progress bar. Backend: PATCH /api/v1/intelligence/updateAuditStage
 * (dulu /api/client/{id}/audit/stage/{stageId}).
 */
export async function ubahAuditStage(clientId, stageId, fields) {
  return request(`/api/v1/intelligence/updateAuditStage?client_id=${clientId}&stage_id=${stageId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });
}

/**
 * [BARU] Live Dashboard per client -- ringkasan total dokumen diproses,
 * jumlah baris jurnal, jumlah yang perlu direview, dan health score.
 * Lihat modules/dashboard.py::ringkas_dashboard_dari_riwayat di backend.
 */
export async function dashboardClient(clientId) {
  return request(`/api/client/${clientId}/dashboard`);
}

/**
 * [BARU] Ringkasan Eksekutif per client -- kartu angka utama
 * (kartu_utama, per_kategori, kesehatan) dihitung real-time dari data
 * tersimpan (gratis, boleh dipanggil berkali-kali), PLUS narasi AI
 * (Saran Cerdas) TERAKHIR yang pernah digenerate untuk client ini
 * (bisa null kalau belum pernah dibuat sama sekali).
 * Lihat modules/dashboard.py::ringkas_eksekutif_dari_riwayat &
 * main.py: GET /api/client/{client_id}/ringkasan-eksekutif
 */
export async function ringkasanEksekutifClient(clientId) {
  return request(`/api/client/${clientId}/ringkasan-eksekutif`);
}

/**
 * [BARU] "Saran Cerdas" -- minta backend generate ULANG narasi AI
 * (DeepSeek) dari angka terkini & simpan sbg riwayat baru. Ini yang
 * benar-benar memanggil DeepSeek (ada biaya/kuota), makanya dipisah jadi
 * POST tersendiri yang dipicu tombol, bukan otomatis jalan tiap kali
 * halaman dibuka. Lihat main.py: POST /api/client/{client_id}/ringkasan-eksekutif
 */
export async function buatSaranCerdas(clientId) {
  return request(`/api/client/${clientId}/ringkasan-eksekutif`, { method: "POST" });
}

/**
 * [BARU] Ringkasan tren saldo bulanan per kategori (ASET/LIABILITAS/dst),
 * dipakai grafik "Tren" di DashboardPage. Lihat main.py:
 * GET /api/client/{client_id}/riwayat-saldo/ringkasan
 *
 * Catatan: datanya baru terisi kalau client ini sudah pernah generate
 * laporan bulanan (POST .../laporan-bulanan/generate) -- kalau belum,
 * `data` akan kosong dan DashboardPage menampilkan pesan "belum ada data".
 */
export async function ringkasanTrenSaldo(clientId, tahun) {
  return request(`/api/client/${clientId}/riwayat-saldo/ringkasan?tahun=${tahun}`);
}

// ------------------------------------------------------------
// [BARU] Klarifikasi (mekanisme tanya balik ke akuntan)
// ------------------------------------------------------------
// Lihat main.py: GET/POST /api/klarifikasi -- pertanyaannya sendiri dibuat
// otomatis di backend (ak.cari_baris_perlu_klarifikasi()) saat file
// diproses, di sini cuma dibungkus jadi 2 fungsi: ambil daftar & jawab.

/**
 * @param {number|string|null} clientId -- opsional, null/undefined berarti semua client
 * @param {string} status -- "pending" (default) | "answered" | "" (semua status)
 */
export async function daftarKlarifikasi(clientId /* optional */, status = "pending") {
  const params = new URLSearchParams();
  if (clientId) params.set("client_id", clientId);
  // Sengaja selalu dikirim (termasuk string kosong) -- backend menganggap
  // status kosong/falsy sbg "tanpa filter status" (lihat main.py).
  params.set("status", status ?? "");
  return request(`/api/klarifikasi?${params.toString()}`);
}

export async function jawabKlarifikasi(pertanyaanId, jawaban) {
  return request(`/api/klarifikasi/${pertanyaanId}/jawab`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jawaban }),
  });
}

// ------------------------------------------------------------
// [BARU] 5 Laporan Keuangan Standar (Neraca, Laba Rugi, Perubahan
// Ekuitas, Arus Kas, CALK)
// ------------------------------------------------------------
// Lihat modules/laporan_keuangan.py::generate_5_laporan_keuangan &
// main.py: POST/GET /api/client/{client_id}/laporan-keuangan[/generate]

/**
 * Generate (atau generate ULANG) 5 Laporan Keuangan Standar dari jurnal
 * yang berstatus "terposting" + COA client, untuk 1 periode. Setiap
 * panggilan membuat snapshot BARU -- histori sebelumnya tidak ditimpa.
 *
 * @param {number|string} clientId
 * @param {{
 *   periode: string,               // mis. "2026-07"
 *   tanggal_mulai?: string,        // opsional, format "YYYY-MM-DD"
 *   tanggal_akhir?: string,        // opsional, format "YYYY-MM-DD"
 *   prive_atau_dividen?: number,
 *   setoran_modal_baru?: number,
 *   penyesuaian_ekuitas_manual?: number,
 * }} opsi
 */
export async function generateLaporanKeuangan(clientId, opsi) {
  return request(`/api/client/${clientId}/laporan-keuangan/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      periode: opsi.periode,
      tanggal_mulai: opsi.tanggal_mulai || null,
      tanggal_akhir: opsi.tanggal_akhir || null,
      prive_atau_dividen: opsi.prive_atau_dividen || 0,
      setoran_modal_baru: opsi.setoran_modal_baru || 0,
      penyesuaian_ekuitas_manual: opsi.penyesuaian_ekuitas_manual || 0,
    }),
  });
}

/**
 * Tanpa `periode`: daftar riwayat semua snapshot laporan keuangan client
 * ini (ringkas, tanpa isi lengkap). Dengan `periode`: snapshot TERBARU
 * untuk periode itu (isi lengkap 5 laporan).
 */
export async function ambilLaporanKeuangan(clientId, periode /* optional */) {
  const query = periode ? `?periode=${encodeURIComponent(periode)}` : "";
  return request(`/api/client/${clientId}/laporan-keuangan${query}`);
}

// [BARU] 8 kartu KPI halaman Dashboard utama (KPIBentoGrid.tsx) --
// GET /api/client/{client_id}/kpi-bento, lihat
// backend/modules/laporan_keuangan.py::susun_kpi_bento_dashboard()
// utk detail hasil & keterbatasannya (heuristik AP/Tax Payable, dst).
// [BARU - filter Cabang Financial Overview] `cabang` opsional (mis.
// "Jakarta"/"Surabaya"), diteruskan ke query string backend -- kosong/
// "All Branches" sengaja TIDAK dikirim (backend anggap sama dgn tidak
// difilter), lihat KPIBentoGrid.tsx utk pemanggilnya.
export async function ambilKpiBento(clientId, tahun /* optional */, cabang /* optional */) {
  const params = new URLSearchParams({ management_client_id: String(clientId) });
  if (tahun) params.set('year', tahun);
  if (cabang && cabang !== 'All Branches') params.set('branch', cabang);
  return requestEnvelope(`/api/v1/reports/financial-statements/overview-kpi?${params}`);
}

// [BARU] Daftar cabang milik client -- sumber dropdown "Branch" di
// OverviewContent.tsx (Financial Overview), menggantikan opsi hardcoded
// "Jakarta"/"Surabaya". Lihat main.py: GET /api/client/{client_id}/branches.
export async function daftarBranches(clientId) {
  // Endpoint lama (/api/v1/overview/getBranches) tidak pernah ada; daftar cabang = dimensi "branch" klien (dimensi_v1.py).
  const data = await requestEnvelope(`/api/v1/management/dimensions?management_client_id=${encodeURIComponent(clientId)}`);
  const cabang = data?.dimensions?.find((d) => d.key === "branch")?.values ?? [];
  return { branches: cabang.map((c) => ({ id: c.name, nama_cabang: c.name })) };
}

// [BARU] Anggaran P&L (YTD s.d. bulan_sampai, opsional per cabang) untuk
// mode "Budget" di KPIBentoGrid.tsx -- menggantikan konstanta hardcoded
// BUDGET di src/lib/financialData.tsx. Lihat main.py:
// GET /api/client/{client_id}/financial-budget.
// @param {number|string} clientId
// @param {number} [tahun]
// @param {number} [bulanSampai] -- default 12 (full year)
// @param {string} [branchId] -- UUID dari daftarBranches(), kosong = semua cabang
export async function ambilFinancialBudget(clientId, tahun, bulanSampai = 12, branchId) {
  const params = new URLSearchParams();
  if (tahun) params.set('tahun', tahun);
  if (bulanSampai) params.set('bulan_sampai', bulanSampai);
  if (branchId) params.set('branch_id', branchId);
  const query = params.toString() ? `?${params.toString()}` : "";
  return request(`/api/v1/overview/getFinancialBudget?client_id=${clientId}${query ? `&${query.slice(1)}` : ""}`);
}

// [BARU] Anggaran P&L untuk kolom "Budget" di kartu "Profitability vs
// Budget" (halaman Profit & Loss), sumber tabel ..._profit and loss_
// finance_budget_li (schema 3_Financial). Bentuk respons SAMA dengan
// ambilFinancialBudget() (revenue, cogs, grossProfit, operatingExpenses,
// ebitda, netProfit, ada_data). Backend: GET /api/client/{id}/pl-budget.
export async function ambilPlBudget(clientId, tahun, bulanSampai = 12) {
  const params = new URLSearchParams();
  if (tahun) params.set('tahun', tahun);
  if (bulanSampai) params.set('bulan_sampai', bulanSampai);
  const query = params.toString() ? `?${params.toString()}` : "";
  return request(`/api/v1/finance/getProfitLossBudget?client_id=${clientId}${query ? `&${query.slice(1)}` : ""}`);
}

// [BARU] Insight P&L untuk panel "AI Performance Insights", sumber tabel
// ..._profit and loss_finance_insights. `modul` default "profit_loss".
// Respons: { modul, insights: [{ id, title, description, metric,
// severity, periode, modul }] }. Backend: GET /api/client/{id}/pl-insights.
export async function ambilPlInsights(clientId, modul = "profit_loss") {
  const params = new URLSearchParams();
  if (modul) params.set('modul', modul);
  return request(`/api/v1/finance/getProfitLossInsights?client_id=${clientId}&${params.toString()}`);
}

// [BARU] Proyeksi arus kas bulanan untuk halaman Cash Flow, sumber tabel
// ..._Cash Flow_cash_flow_forecast. Respons: { forecast: [{ tahun, bulan,
// begin_cash, operating_cf, investing_cf, financing_cf, net_change,
// end_cash }] } dalam Rupiah penuh. Backend: GET
// /api/client/{id}/cash-flow-forecast.
export async function ambilCashFlowForecast(clientId, tahun) {
  const query = tahun ? `?tahun=${encodeURIComponent(tahun)}` : "";
  return request(`/api/v1/finance/getCashFlowForecast?client_id=${clientId}${query ? `&${query.slice(1)}` : ""}`);
}

// [BARU] Register aset tetap per-unit (Fixed Asset Register & Depreciation
// di halaman Assets), sumber tabel assets_equity_assets_fixed_assets
// (schema 4_Assets_Equity). Menggantikan sumber lama hasil upload file
// "Aset Tetap" di public.hasil (lihat assetRegisterBridge.ts).
// Backend: GET /api/client/{client_id}/assets -> dbc.ambil_fixed_assets().
export async function ambilFixedAssets(clientId) {
  return request(`/api/v1/asset/getFixedAssets?client_id=${clientId}`);
}

/**
 * [BARU] Tambah aset tetap baru. Backend: POST /api/client/{id}/assets ->
 * dbc.tambah_fixed_asset(). `fields` bebas berisi kombinasi name/category/
 * purchase_date/cost/residual_value/useful_life_years/depreciation_method/
 * location/department (name & cost wajib).
 */
export async function tambahFixedAsset(clientId, fields) {
  return request(`/api/v1/asset/addFixedAsset?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });
}

/**
 * [BARU] Ubah field aset tetap yang ada (partial update -- hanya field yang
 * diisi di `fields` yang dikirim/diubah). Backend:
 * PATCH /api/client/{id}/assets/{assetId} -> dbc.ubah_fixed_asset().
 */
export async function ubahFixedAsset(clientId, assetId, fields) {
  return request(`/api/v1/asset/updateFixedAsset?client_id=${clientId}&asset_id=${assetId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });
}

/**
 * [BARU] Tandai aset sebagai disposed (permanen). Backend:
 * PATCH /api/client/{id}/assets/{assetId}/dispose -> dbc.disposisi_fixed_asset().
 */
export async function disposisiFixedAsset(clientId, assetId, disposalDate, disposalValue) {
  return request(`/api/v1/asset/disposeFixedAsset?client_id=${clientId}&asset_id=${assetId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ disposal_date: disposalDate, disposal_value: disposalValue || 0 }),
  });
}

// [BARU] Laporan bulanan (Trial Balance/Laba Rugi/Balance Sheet Jan-Des
// dalam 1 tabel, tiap bulan kumulatif YTD) -- dipakai halaman Financial
// Statements (Profit & Loss, Balance Sheet, Cash Flow) utk chart & tabel
// tren bulanan. Lihat backend/modules/laporan_keuangan.py::
// susun_laporan_bulanan_setahun() utk skema lengkap hasilnya.
//
// GET akan 404 kalau laporan bulanan tahun ini belum PERNAH digenerate
// utk client ini -- pemanggil (lihat useLaporanBulananTahun.ts) sebaiknya
// fallback ke generateLaporanBulanan() saat ambilLaporanBulanan() gagal.
export async function ambilLaporanBulanan(clientId, tahun) {
  // Mesin yang sama dengan halaman Financial Statements: backend/modules/financial_statements/ringkasan_v1.py
  const params = new URLSearchParams({ management_client_id: String(clientId), year: String(tahun) });
  return { hasil: await requestEnvelope(`/api/v1/reports/financial-statements/monthly-summary?${params}`) };
}

/**
 * Generate ulang laporan bulanan tahun ini dari jurnal+COA client SEKARANG
 * (snapshot baru, menimpa hasil `laporan_bulanan_{tahun}` yang lama --
 * beda dari laporan-keuangan/generate yang selalu bikin histori baru).
 * @param {number|string} clientId
 * @param {number} tahun
 */
export async function generateLaporanBulanan(clientId, tahun) {
  // Backend selalu menghitung dari jurnal posted terbaru, jadi "generate" = ambil lagi.
  return ambilLaporanBulanan(clientId, tahun);
}

/** URL unduh template Excel kosong 31 sheet -- dipakai lewat <a href>, bukan fetch. */
export function urlTemplateLaporanKeuangan() {
  return `${API_BASE_URL}/api/template-laporan-keuangan`;
}

// ------------------------------------------------------------
// Export 18-Sheet Lengkap (Excel) -- POST /api/client/{client_id}/export-18-sheet
// ------------------------------------------------------------
// [FIX] Backend sudah pindah dari export-14-sheet ke export-18-sheet
// (lihat main.py: Export18SheetRequest, endpoint POST .../export-18-sheet
// & .../export-18-sheet-json) -- endpoint export-14-sheet yang lama SUDAH
// TIDAK ADA lagi di backend, jadi fungsi lama di sini (exportLaporan14Sheet/
// exportLaporan14SheetJson) memanggil URL yang akan selalu 404. 4 sheet baru
// ditambahkan di backend: "Laporan Perubahan Ekuitas", "Laporan Arus Kas",
// "Catatan Laporan Keuangan (CALK)", "Rekonsiliasi Fiskal" -- disisipkan di
// antara sheet lama (posisi 11-13 & 17), jadi urutan lengkap sekarang:
// Petunjuk & Asumsi, COA, Neraca Saldo Awal, GL <tahun>, Buku Bantu Piutang,
// Buku Bantu Hutang, Buku Bantu Aktiva Tetap, Trial Balance Bulanan, Laba
// Rugi Bulanan, Balance Sheet Bulanan, Laporan Perubahan Ekuitas, Laporan
// Arus Kas, CALK, Ringkasan, BS Lampiran SPT, PNL Lampiran SPT, Rekonsiliasi
// Fiskal, PPh Badan 31E.
//
// Beda dari request() biasa: endpoint ini POST (butuh body JSON + header
// Authorization), tapi responsnya FILE BINARY (StreamingResponse .xlsx),
// bukan JSON -- jadi tidak bisa lewat request()/`<a href>` biasa (yang
// cuma bisa GET tanpa header). Di sini fetch manual -> ambil sebagai
// Blob -> trigger download lewat elemen <a> sementara (createObjectURL).
//
// Menggabungkan otomatis (di backend): COA, jurnal terposting, GL,
// Buku Bantu Piutang/Hutang/Aktiva Tetap, Trial Balance/Laba Rugi/
// Balance Sheet Bulanan, Perubahan Ekuitas, Arus Kas, CALK, PPh Badan 31E,
// Lampiran SPT BS/PNL, Rekonsiliasi Fiskal, Ringkasan -- generate ulang
// otomatis kalau laporan keuangan / PPh Badan tahun itu belum pernah
// dibuat (sama seperti endpoint generate masing-masing).

/**
 * @param {number|string} clientId
 * @param {{
 *   tahun: number,                        // wajib, mis. 2025
 *   tahun_sebelumnya?: number,            // opsional, untuk kolom komparatif Neraca
 *   metode_penyusutan?: "komersial"|"fiskal", // default "komersial"
 *   prive_atau_dividen?: number,
 *   setoran_modal_baru?: number,
 *   penyesuaian_ekuitas_manual?: number,
 *   nama_perusahaan?: string,             // override nama di sheet "Petunjuk & Asumsi"
 *   kompensasi_kerugian_fiskal?: number,
 *   kredit_pajak?: Record<string, number>,
 *   skema_pajak?: string,                 // [BARU] default "Tarif Umum Pasal 17/31E", dipakai HANYA kalau PPh Badan tahun ini belum pernah digenerate
 *   tambahan_peredaran_bruto_lainnya?: number, // [BARU]
 *   retur_pengurangan_peredaran_bruto?: number, // [BARU]
 *   keterangan_peredaran_bruto?: string,  // [BARU]
 * }} opsi
 * @returns {Promise<{filename: string}>} -- resolve setelah file mulai diunduh browser
 */
export async function exportLaporan18Sheet(clientId, opsi) {
  const headers = { "Content-Type": "application/json" };
  if (_token) headers["Authorization"] = `Bearer ${_token}`;

  const res = await fetch(`${API_BASE_URL}/api/client/${clientId}/export-18-sheet`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      tahun: opsi.tahun,
      tahun_sebelumnya: opsi.tahun_sebelumnya || null,
      metode_penyusutan: opsi.metode_penyusutan || "komersial",
      prive_atau_dividen: opsi.prive_atau_dividen || 0,
      setoran_modal_baru: opsi.setoran_modal_baru || 0,
      penyesuaian_ekuitas_manual: opsi.penyesuaian_ekuitas_manual || 0,
      nama_perusahaan: opsi.nama_perusahaan || null,
      kompensasi_kerugian_fiskal: opsi.kompensasi_kerugian_fiskal || 0,
      kredit_pajak: opsi.kredit_pajak || null,
      skema_pajak: opsi.skema_pajak || "Tarif Umum Pasal 17/31E",
      tambahan_peredaran_bruto_lainnya: opsi.tambahan_peredaran_bruto_lainnya || 0,
      retur_pengurangan_peredaran_bruto: opsi.retur_pengurangan_peredaran_bruto || 0,
      keterangan_peredaran_bruto: opsi.keterangan_peredaran_bruto || null,
    }),
  });

  if (!res.ok) {
    // Error dari endpoint ini tetap JSON (HTTPException FastAPI), beda dari respons sukses (file).
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  const blob = await res.blob();

  // Ambil nama file dari header Content-Disposition kalau ada, fallback ke nama default.
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/);
  const filename = match ? match[1] : `Laporan_Keuangan_${opsi.tahun}_18_Sheet.xlsx`;

  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);

  return { filename };
}

/**
 * Versi JSON dari exportLaporan18Sheet() -- dipakai untuk
 * menampilkan ke-18 sheet LANGSUNG DI LAYAR (tab per-sheet), bukan
 * memicu download file. Menerima opsi yang SAMA PERSIS dengan
 * exportLaporan18Sheet() (lihat dokumentasi @param di atasnya).
 *
 * @param {number|string} clientId
 * @param {object} opsi -- sama seperti parameter exportLaporan18Sheet()
 * @returns {Promise<{sheets: Array<{nama: string, rows: any[][]}>}>}
 */
export async function exportLaporan18SheetJson(clientId, opsi) {
  const headers = { "Content-Type": "application/json" };
  if (_token) headers["Authorization"] = `Bearer ${_token}`;

  const res = await fetch(`${API_BASE_URL}/api/client/${clientId}/export-18-sheet-json`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      tahun: opsi.tahun,
      tahun_sebelumnya: opsi.tahun_sebelumnya || null,
      metode_penyusutan: opsi.metode_penyusutan || "komersial",
      prive_atau_dividen: opsi.prive_atau_dividen || 0,
      setoran_modal_baru: opsi.setoran_modal_baru || 0,
      penyesuaian_ekuitas_manual: opsi.penyesuaian_ekuitas_manual || 0,
      nama_perusahaan: opsi.nama_perusahaan || null,
      kompensasi_kerugian_fiskal: opsi.kompensasi_kerugian_fiskal || 0,
      kredit_pajak: opsi.kredit_pajak || null,
      skema_pajak: opsi.skema_pajak || "Tarif Umum Pasal 17/31E",
      tambahan_peredaran_bruto_lainnya: opsi.tambahan_peredaran_bruto_lainnya || 0,
      retur_pengurangan_peredaran_bruto: opsi.retur_pengurangan_peredaran_bruto || 0,
      keterangan_peredaran_bruto: opsi.keterangan_peredaran_bruto || null,
    }),
  });

  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  return res.json();
}

/**
 * @deprecated [FIX] Nama lama, endpoint export-14-sheet SUDAH TIDAK ADA di
 * backend -- dipertahankan sebagai alias tipis ke exportLaporan18Sheet()
 * SEMATA supaya file lain (mis. halaman React yang belum sempat diaudit di
 * sesi ini) yang masih memanggil exportLaporan14Sheet() tidak langsung
 * pecah/404 kalau lupa di-update. GANTI pemanggilnya ke exportLaporan18Sheet()
 * -- alias ini sebaiknya dihapus setelah semua call-site dipastikan pindah.
 */
export async function exportLaporan14Sheet(clientId, opsi) {
  return exportLaporan18Sheet(clientId, opsi);
}

/** @deprecated lihat catatan exportLaporan14Sheet() di atas -- pakai exportLaporan18SheetJson(). */
export async function exportLaporan14SheetJson(clientId, opsi) {
  return exportLaporan18SheetJson(clientId, opsi);
}

// ------------------------------------------------------------
// [FASE 5/6 -- roadmap CALK] CALK Resmi (docx/PDF) -- BEDA dari
// `laporan.calk` di atas (ambilLaporanKeuangan()/generateLaporanKeuangan()
// balikin field "calk" yang isinya cuma RINCIAN AKUN per kategori +
// kerangka_catatan generik -- itu ringkasan JSON dipakai buat sheet
// Excel/tab preview, BUKAN dokumen resmi).
//
// Endpoint di bawah ini (lihat main.py, modules/calk_export.py) generate
// DOKUMEN CALK LENGKAP bergaya akuntan publik -- dwibahasa ID/EN, 15+
// note bernomor otomatis (Umum, Kebijakan Akuntansi, Kas, Piutang, Aset
// Tetap dst), sebagai file .docx DAN .pdf sekaligus.
// ------------------------------------------------------------

/**
 * Simpan/update profil Note 1 (Umum) & Note 2 (Kebijakan Akuntansi) --
 * akta pendirian, notaris, SK Kemenkumham, susunan komisaris/direksi,
 * dst. Field PERSIS sama dengan CalkProfilRequest (main.py). Tiap
 * panggilan bikin entri baru (histori tidak ditimpa di backend) --
 * ambilCalkProfil() selalu balikin yang TERBARU.
 * @param {number|string} clientId
 * @param {object} profil -- lihat CalkProfilForm.jsx utk field lengkap
 */
export async function simpanCalkProfil(clientId, profil) {
  return request(`/api/client/${clientId}/calk/profil`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profil),
  });
}

/**
 * Ambil profil CALK TERBARU client ini. Balik {profil_id: null, profil: {}}
 * (BUKAN 404) kalau belum pernah diisi.
 */
export async function ambilCalkProfil(clientId) {
  return request(`/api/client/${clientId}/calk/profil`);
}

/**
 * Generate CALK lengkap (docx + pdf) untuk 2 periode (sekarang vs
 * pembanding). Kalau snapshot laporan keuangan periode itu belum ada,
 * backend generate otomatis (asal tanggal_mulai/tanggal_akhir diisi).
 *
 * @param {number|string} clientId
 * @param {{
 *   periode_now: string, tanggal_mulai_now?: string, tanggal_akhir_now: string,
 *   periode_lalu: string, tanggal_mulai_lalu?: string, tanggal_akhir_lalu: string,
 *   pph_badan_analisis_id?: number,
 *   pph_final_umkm?: { peredaran_bruto_now: number, pph_final_now: number,
 *                       peredaran_bruto_lalu?: number, pph_final_lalu?: number, tarif?: number },
 *   pihak_berelasi?: { id: string[], en: string[] },
 *   peristiwa_setelah_neraca?: { id: string[], en: string[] },
 *   tanggal_persetujuan?: string,
 *   nama_penanggung_jawab_id?: string, nama_penanggung_jawab_en?: string,
 * }} opsi
 * @returns {Promise<{calk_id: number, docx_filename: string, pdf_filename: string,
 *   nomor_note_terakhir: number, daftar_note_ditulis: object[], peringatan: string[]}>}
 */
export async function generateCalk(clientId, opsi) {
  return request(`/api/client/${clientId}/calk/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(opsi),
  });
}

/** Riwayat semua CALK yang pernah digenerate client ini, terbaru dulu. */
export async function riwayatCalk(clientId) {
  return request(`/api/client/${clientId}/calk/riwayat`);
}

/**
 * [BARU] Riwayat semua perhitungan PPh Badan (Pasal 31E) yang pernah
 * digenerate client ini, terbaru dulu -- dipakai halaman Reports (kategori
 * "tax"). Lihat GET /api/client/{client_id}/pph-badan/riwayat di main.py.
 * @param {number|string} clientId
 * @param {number} [tahunPajak] -- opsional, filter 1 tahun pajak saja
 */
export async function riwayatPphBadan(clientId, tahunPajak) {
  const query = tahunPajak ? `?tahun_pajak=${encodeURIComponent(tahunPajak)}` : "";
  return request(`/api/client/${clientId}/pph-badan/riwayat${query}`);
}

/**
 * Unduh file CALK (docx/pdf) yang sudah digenerate -- pola SAMA dgn
 * exportLaporan18Sheet() di atas (endpoint balikin file binary +
 * butuh header Authorization, jadi tidak bisa lewat `<a href>` polos).
 * @param {number|string} clientId
 * @param {number|string} calkId
 * @param {"pdf"|"docx"} [format="pdf"]
 * @returns {Promise<{filename: string}>}
 */
export async function downloadCalk(clientId, calkId, format = "pdf") {
  const headers = {};
  if (_token) headers["Authorization"] = `Bearer ${_token}`;

  const res = await fetch(
    `${API_BASE_URL}/api/client/${clientId}/calk/${calkId}/download?format=${format}`,
    { headers },
  );

  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/);
  const filename = match ? match[1] : `CALK_client${clientId}.${format}`;

  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);

  return { filename };
}

// ------------------------------------------------------------
// [BARU] Jurnal Posting (draft -> terposting) -- prasyarat Laporan
// Keuangan, karena generate_5_laporan_keuangan() sengaja hanya memakai
// jurnal yang SUDAH dikonfirmasi, bukan draf mentah hasil proses file.
// ------------------------------------------------------------

/**
 * @param {number|string} clientId
 * @param {string} status -- "draft" (default, "perlu posting") | "terposting" | "ditolak" | "" (semua status)
 */
export async function daftarJournalEntries(clientId, status = "") {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const qs = params.toString();
  return request(`/api/client/${clientId}/journal-entries${qs ? `?${qs}` : ""}`);
}

export async function daftarJurnalPosting(clientId, status = "draft") {
  // [DIPERBAIKI] Sebelumnya: `const query = status ? \`?status=...\` : "";`
  // -- kalau `status` string kosong ('', dipakai TransactionsContext.tsx/
  // useAuditTrail.ts/clientActivityBridge.ts untuk maksud "semua status"),
  // kondisi itu falsy sehingga query string TIDAK disertakan sama sekali
  // (bukan "?status=" kosong). Request yang terkirim jadi
  // `/api/client/{id}/jurnal-posting` tanpa parameter `status` apa pun --
  // padahal endpoint itu (lihat api_daftar_jurnal_posting di main.py)
  // punya default `status: Optional[str] = "draft"` di FastAPI, yang HANYA
  // dipakai kalau parameter memang tidak ada di URL. Akibatnya: pemanggilan
  // yang bermaksud "ambil semua status (draft+terposting+ditolak)" diam-
  // diam kembali jadi "draft saja" -- transaksi yang sudah diposting/
  // ditolak tidak pernah ikut kebaca lagi setelah refetch dari backend.
  //
  // Fix: SELALU sertakan query string `?status=`, apa pun isinya (termasuk
  // kosong) -- persis kontrak yang didokumentasikan endpoint ini sendiri
  // ("...atau ?status= (kosong) untuk semua status"). `encodeURIComponent('')`
  // menghasilkan string kosong, jadi status='' tetap menghasilkan
  // `?status=` (parameter ADA di URL, nilainya kosong) -- FastAPI
  // membaca ini sebagai status="" (bukan memakai default "draft"), lalu
  // `status_final = status if status else None` di main.py menerjemahkannya
  // jadi None -> semua status, sesuai maksud pemanggil.
  return request(`/api/client/${clientId}/jurnal-posting?status=${encodeURIComponent(status)}`);
}

export async function konfirmasiPosting(clientId, postingId, opsi = {}) {
  return request(`/api/client/${clientId}/jurnal-posting/${postingId}/konfirmasi`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(opsi),
  });
}

export async function tolakPosting(clientId, postingId, alasan) {
  return request(`/api/client/${clientId}/jurnal-posting/${postingId}/tolak`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alasan }),
  });
}

/**
 * [BARU] Konfirmasi SEKALIGUS semua baris draft milik satu hasil_id (satu
 * file upload), bungkus dari POST /api/client/{client_id}/jurnal-posting/
 * hasil/{hasil_id}/konfirmasi-semua (lihat main.py). Baris yang akunnya
 * masih placeholder (mengandung "/") OTOMATIS DILEWATI oleh backend --
 * tidak pernah salah posting ke akun yang belum jelas, harus tetap
 * dikonfirmasi satu-satu lewat konfirmasiPosting() setelah diisi manual.
 *
 * Dipakai ChatPage.jsx supaya jurnal hasil upload di obrolan langsung
 * ter-posting otomatis (tanpa akuntan wajib mampir ke halaman "Laporan
 * Keuangan" > "Jurnal Perlu Posting" dulu), selama akunnya sudah pasti.
 *
 * @param {number|string} clientId
 * @param {number|string} hasilId
 * @returns {Promise<{pesan: string, diposting: number, dilewati_placeholder: number}>}
 */
export async function konfirmasiPostingMassal(clientId, hasilId) {
  return request(`/api/client/${clientId}/jurnal-posting/hasil/${hasilId}/konfirmasi-semua`, {
    method: "POST",
  });
}

// [BARU - persist edit/posting halaman Transaksi frontend] 3 fungsi di
// bawah membungkus 3 endpoint baru di main.py (PATCH edit satu baris,
// POST buat jurnal manual, POST posting massal lewat daftar id eksplisit)
// -- dipakai src/app/transactions/context/TransactionsContext.tsx supaya
// edit/posting/jurnal-baru di halaman Transaksi BENAR-BENAR tersimpan ke
// database, bukan cuma state React lokal seperti sebelumnya.

/**
 * Edit satu baris jurnal yang sudah ada. `perubahan` hanya boleh berisi
 * field yang MAU diubah (lihat UpdateJurnalPostingRequest di main.py) --
 * field yang tidak disertakan di objek ini TIDAK disentuh di database.
 * @param {number|string} clientId
 * @param {number} postingId
 * @param {Record<string, unknown>} perubahan
 */
export async function updateJurnalPosting(clientId, postingId, perubahan) {
  return request(`/api/client/${clientId}/jurnal-posting/${postingId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(perubahan),
  });
}

/**
 * Buat baris jurnal baru secara manual (dua kaki debet+kredit sekaligus,
 * harus balance -- lihat api_buat_jurnal_manual() di main.py).
 * @param {number|string} clientId
 * @param {Record<string, unknown>} jurnalBaru
 * @returns {Promise<{berhasil: boolean, posting_id: number}>}
 */
export async function buatJurnalManual(clientId, jurnalBaru) {
  return request(`/api/client/${clientId}/jurnal-posting/manual`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(jurnalBaru),
  });
}

/**
 * Posting banyak baris 'draft' sekaligus jadi 'terposting', dipilih lewat
 * daftar posting_id eksplisit (bukan satu hasil_id seperti
 * konfirmasiPostingMassal() di atas) -- dipakai tombol "Posting Semua" di
 * halaman Transaksi & versi per-kelompok di 5 sub halamannya.
 * @param {number|string} clientId
 * @param {number[]} postingIds
 * @returns {Promise<{berhasil: boolean, diposting: number, dilewati_placeholder: number, tidak_ditemukan: number}>}
 */
export async function postingMassalByIds(clientId, postingIds) {
  return request(`/api/client/${clientId}/jurnal-posting/posting-massal-by-ids`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ posting_ids: postingIds }),
  });
}

// [BARU] Modul Bank & Cash -- tabel finance_transaction_bank_cash, dipakai
// halaman Cash Payment/Cash Receipt (menggantikan sumber data lama yang
// lewat jurnal-posting umum). 5 fungsi di bawah pola-nya identik dengan
// daftarJurnalPosting/updateJurnalPosting/buatJurnalManual/
// postingMassalByIds/tolakPosting di atas, cuma menunjuk endpoint
// /bank-cash -- lihat bankCashBridge.ts untuk pemetaan ke Transaction.

/**
 * @param {number|string} clientId
 * @param {string} status -- "" (default, semua status) | "draft" | "terposting" | "ditolak"
 */
export async function daftarBankCash(clientId, status = "") {
  return request(`/api/v1/transaction/getBankCash?client_id=${clientId}&status=${encodeURIComponent(status)}`);
}

/**
 * @param {number|string} clientId
 * @param {string} bankCashId -- UUID finance_transaction_bank_cash.id (BUKAN
 *   number -- diperbaiki, sebelumnya JSDoc ini salah menyebut number dari
 *   sebelum id kolom ini jadi UUID)
 * @param {Record<string, unknown>} perubahan
 */
export async function updateBankCash(clientId, bankCashId, perubahan) {
  return request(`/api/v1/transaction/updateBankCash?client_id=${clientId}&bank_cash_id=${bankCashId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(perubahan),
  });
}

/**
 * @param {number|string} clientId
 * @param {Record<string, unknown>} bankCashBaru -- wajib menyertakan jenis_dokumen: 'cash_payment' | 'cash_receipt'
 * @returns {Promise<{berhasil: boolean, bank_cash_id: string}>} bank_cash_id
 *   adalah UUID (diperbaiki -- sebelumnya JSDoc ini salah menyebut number)
 */
export async function buatBankCashManual(clientId, bankCashBaru) {
  return request(`/api/v1/transaction/addBankCashManual?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bankCashBaru),
  });
}

/**
 * @param {number|string} clientId
 * @param {string[]} ids -- UUID finance_transaction_bank_cash.id (diperbaiki
 *   -- sebelumnya JSDoc ini salah menyebut number[])
 */
export async function postingMassalBankCashByIds(clientId, ids) {
  return request(`/api/v1/transaction/postBankCashBulk?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids }),
  });
}

/**
 * @param {number|string} clientId
 * @param {string} bankCashId -- UUID finance_transaction_bank_cash.id
 *   (diperbaiki -- sebelumnya JSDoc ini salah menyebut number)
 * @param {string} [alasan]
 */
export async function tolakBankCash(clientId, bankCashId, alasan) {
  return request(`/api/v1/transaction/rejectBankCash?client_id=${clientId}&bank_cash_id=${bankCashId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alasan }),
  });
}

/**
 * [BARU] Riwayat aktivitas (Audit Trail) SATU baris Bank & Cash manual
 * (prefix "BC-" -- lihat auditTrailBridge.ts). Baris "JE-" (dari
 * jurnal_posting) tetap pakai auditLogClient() di atas.
 * @param {number|string} clientId
 * @param {string} bankCashId
 */
export async function bankCashActivityLogClient(clientId, bankCashId) {
  return request(`/api/v1/transaction/getBankCashActivityLog?client_id=${clientId}&bank_cash_id=${bankCashId}`);
}

// [BARU] Modul Other (jurnal lain-lain) -- tabel finance_transaction_other,
// dipakai halaman Other (menggantikan sumber data lama yang lewat
// jurnal-posting umum + tebakan kategori/nama akun). Pola identik 5 fungsi
// Bank & Cash di atas, bedanya update/posting/tolak dipanggil dengan je_id
// (string, mis. "OTH-a1b2c3d4") -- bukan id numerik -- karena satu entri
// Other = dua baris (leg debet + leg kredit) yang dikelompokkan lewat
// je_id yang sama. Lihat otherBridge.ts untuk pemetaan ke Transaction.

/**
 * @param {number|string} clientId
 * @param {string} status -- "" (default, semua status) | "Unposted" | "Posted" | "Draft" | "Reconciled" | "Voided"
 */
export async function daftarFinanceOther(clientId, status = "") {
  return request(`/api/v1/transaction/getFinanceOther?client_id=${clientId}&status=${encodeURIComponent(status)}`);
}

/**
 * @param {number|string} clientId
 * @param {string} jeId -- mis. "OTH-a1b2c3d4"
 * @param {Record<string, unknown>} perubahan
 */
export async function updateFinanceOther(clientId, jeId, perubahan) {
  return request(`/api/v1/transaction/updateFinanceOther?client_id=${clientId}&je_id=${encodeURIComponent(jeId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(perubahan),
  });
}

/**
 * @param {number|string} clientId
 * @param {Record<string, unknown>} entriBaru
 * @returns {Promise<{berhasil: boolean, je_id: string}>}
 */
export async function buatFinanceOtherManual(clientId, entriBaru) {
  return request(`/api/v1/transaction/addFinanceOtherManual?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(entriBaru),
  });
}

/**
 * @param {number|string} clientId
 * @param {string[]} jeIds
 */
export async function postingMassalFinanceOtherByJeIds(clientId, jeIds) {
  return request(`/api/v1/transaction/postFinanceOtherBulk?client_id=${clientId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ je_ids: jeIds }),
  });
}

/**
 * @param {number|string} clientId
 * @param {string} jeId
 * @param {string} [alasan]
 */
export async function tolakFinanceOther(clientId, jeId, alasan) {
  return request(`/api/v1/transaction/rejectFinanceOther?client_id=${clientId}&je_id=${encodeURIComponent(jeId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alasan }),
  });
}

// ------------------------------------------------------------
// [BARU] Rekonsiliasi Lintas-Dokumen (cross-matching)
// ------------------------------------------------------------
// Lihat modules/cross_matching.py::jalankan_rekonsiliasi_lintas_dokumen &
// main.py: GET /api/client/{client_id}/rekonsiliasi-lintas-dokumen
//
// Rule-based (bukan AI generatif) -- mencocokkan 3 pasangan dokumen
// sekaligus dari data yang sudah tersimpan untuk 1 client:
//   1. bank_vs_piutang       -- mutasi bank masuk <-> piutang lunas
//   2. ppn_vs_spt            -- PPN Keluaran (faktur pajak) <-> SPT Masa PPN
//   3. slip_gaji_vs_absensi  -- slip gaji <-> rekap absensi
// Hasil "TIDAK_KETEMU"/"PERLU_DICEK"/"SELISIH" tetap wajib direview
// manusia -- endpoint ini mempercepat proses cari, bukan menggantikan
// keputusan akuntan.

/**
 * @param {number|string} clientId
 * @param {string} [npwpPerusahaan] -- opsional. Kalau diisi, hanya faktur
 *   pajak dengan npwp_penjual == ini yang dihitung sbg PPN Keluaran
 *   perusahaan (lihat cocokkan_ppn_faktur_spt di backend).
 */
export async function rekonsiliasiLintasDokumen(clientId, npwpPerusahaan /* optional */) {
  const query = npwpPerusahaan ? `?npwp_perusahaan=${encodeURIComponent(npwpPerusahaan)}` : "";
  return request(`/api/client/${clientId}/rekonsiliasi-lintas-dokumen${query}`);
}

// ------------------------------------------------------------
// [BARU] Deteksi & Pencegahan Kesalahan -- Pembelian (PO/Invoice)
// ------------------------------------------------------------
// Lihat modules/deteksi_kesalahan_pembelian.py::jalankan_deteksi_kesalahan_pembelian
// & main.py: POST /api/client/{client_id}/deteksi-kesalahan-pembelian
//
// 7 pengecekan rule-based (bukan AI generatif) atas data Pembelian
// (PO/Invoice) yang sudah tersimpan untuk 1 client:
//   1. po_invoice           -- Pencocokan PO <-> Invoice
//   2. pph23_jasa           -- Deteksi PPh 23 atas jasa
//   3. harga_tidak_wajar    -- Deteksi harga tidak wajar (riwayat)
//   4. supplier_baru        -- Deteksi supplier baru
//   5. validasi_tanggal     -- Validasi tanggal
//   6. rekap_supplier       -- Rekap per Supplier
//   7. cross_check_ap_aging -- Cross-check ke AP Aging
// Hasil "PERLU_DICEK"/"PERLU REVIEW"/"SELISIH" tetap wajib direview
// manusia -- endpoint ini mempercepat proses cari, bukan menggantikan
// keputusan akuntan.

/**
 * @param {number|string} clientId
 * @param {string[]} checks -- kode item yang mau dijalankan (lihat daftar di
 *   atas). Array kosong ([]) berarti jalankan SEMUA 7 pengecekan sekaligus.
 * @returns {Promise<Record<string, {hasil: any[], ringkasan: object}>>}
 *   -- object dgn key = kode check yang diminta, value = hasil pengecekan itu.
 */
export async function deteksiKesalahanPembelian(clientId, checks = []) {
  return request(`/api/client/${clientId}/deteksi-kesalahan-pembelian`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ checks }),
  });
}

// ------------------------------------------------------------
// [BARU] Chart of Accounts (COA) permanen per client
// ------------------------------------------------------------
// Lihat main.py: GET/POST /api/client/{client_id}/coa,
// POST /api/client/{client_id}/coa/akun,
// PUT/DELETE /api/client/{client_id}/coa/akun/{akun_id}
//
// Satu akun COA berbentuk:
//   { no_akun, nama_akun, kategori?, sub_kategori?, normal_saldo?,
//     saldo_awal?, segment?, arus_kas?, keterangan? }
// kategori (dipakai sbg "Kelompok"): Aset/Liabilitas/Ekuitas/Pendapatan/Beban
//   (bebas, tidak divalidasi ketat)
// sub_kategori: "Subkelompok", mis. "Aset Lancar", "Beban Operasional"
// normal_saldo ("Saldo Normal"): Debit/Kredit
// arus_kas: label bebas, mis. "Kas & Setara Kas"/"Operasi"/"Investasi"/"Pendanaan"/"Nonkas"
// segment: label bebas per client, mis. "Umum"/"Semua"/nama proyek-aset
// keterangan: catatan bebas per akun
//
// Kolom "Laporan" (Balance Sheet / Laba Rugi) TIDAK disimpan di DB --
// diturunkan otomatis dari kategori (lihat LAPORAN_DARI_KATEGORI di
// ChartOfAccountsPage.jsx), supaya tidak ada 2 sumber kebenaran yang bisa
// tidak sinkron kalau kategori diedit belakangan.

/**
 * Ambil seluruh COA permanen milik satu client.
 * @param {number|string} clientId
 * @returns {Promise<{coa: Array}>}
 */
export async function ambilCoaClient(clientId) {
  return request(`/api/client/${clientId}/coa`);
}

/**
 * Simpan COA client sekaligus -- dipakai setelah import file Excel
 * (di-parse di frontend) atau setelah edit banyak baris di tabel.
 * @param {number|string} clientId
 * @param {Array<{no_akun:string,nama_akun:string,kategori?:string,sub_kategori?:string,normal_saldo?:string,saldo_awal?:number}>} akun
 * @param {boolean} [gantiSemua=true] -- true = replace total, false = tambah/update sebagian
 */
export async function simpanCoaBulk(clientId, akun, gantiSemua = true) {
  return request(`/api/client/${clientId}/coa`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ akun, ganti_semua: gantiSemua }),
  });
}

/** Tambah satu akun COA baru untuk client. */
export async function tambahAkunCoa(clientId, akun) {
  return request(`/api/client/${clientId}/coa/akun`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(akun),
  });
}

/** Perbarui satu akun COA (mis. mengisi kategori yang tadinya kosong). */
export async function updateAkunCoa(clientId, akunId, akun) {
  return request(`/api/client/${clientId}/coa/akun/${akunId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(akun),
  });
}

/** Hapus satu akun COA. */
export async function hapusAkunCoa(clientId, akunId) {
  return request(`/api/client/${clientId}/coa/akun/${akunId}`, {
    method: "DELETE",
  });
}

// ------------------------------------------------------------
// [BARU] Kertas Kerja Laporan Keuangan -- generate dari BANYAK file PDF
// rekening koran sekaligus (lihat modules/kertas_kerja.py::
// generate_kertas_kerja() + tulis_kertas_kerja_excel()).
//
// Backend sekarang mengekstrak file-file PDF itu PARALEL (lihat
// PDF_PARALEL_MAKS di kertas_kerja.py, default 4 file sekaligus) --
// makanya endpoint ini dibuat versi STREAM (SSE), supaya user lihat
// progress PER FILE (bukan loading kosong yang baru menampilkan hasil
// setelah SEMUA file selesai, yang bisa terasa "diam" cukup lama untuk
// batch banyak bulan/bank).
//
// [CATATAN INTEGRASI] Path endpoint di bawah
// ("/api/client/{clientId}/kertas-kerja/generate/stream") mengikuti pola
// penamaan endpoint lain di main.py (mis. .../export-18-sheet,
// .../proses-file-batch) -- SESUAIKAN persis dengan nama route yang
// didaftarkan di main.py kalau ternyata beda. Skema event & cara parsing
// SSE-nya SENGAJA dibuat identik dengan prosesFileStream() di atas
// (fetch + ReadableStream manual, bukan EventSource bawaan -- alasan
// sama: EventSource cuma bisa GET & tidak bisa kirim header
// Authorization), jadi kalau backend memakai helper SSE yang sama
// dengan proses_file_stream() di main.py, format framing "data: ...\n\n"
// otomatis kompatibel tanpa penyesuaian tambahan.
// ------------------------------------------------------------

/**
 * generateKertasKerjaStream -- async generator versi SSE untuk generate
 * Kertas Kerja Laporan Keuangan dari banyak file PDF rekening koran
 * sekaligus. Yield satu OBJEK EVENT tiap kali backend melapor progress:
 *
 *   { type: "progress", file: string, status: "queued"|"processing"|"done"|"cache_hit"|"error", pesan?: string }
 *   { type: "result", client_id, tahun, nama_file, file_base64, ringkasan, peringatan }
 *   { type: "error", pesan: string }
 *
 * Event terakhir SEBELUM selesai selalu "result" (skema sengaja dibuat
 * IDENTIK dengan response endpoint generate-kertas-kerja non-streaming --
 * jadi logic "baca hasil akhir" tidak berubah, cuma cara terima eventnya)
 * atau "error" (gagal total, mis. semua PDF gagal diekstrak / akun
 * staging belum ditandai di COA -- lihat ValueError di
 * kertas_kerja.generate_kertas_kerja()).
 *
 * status "cache_hit" (di luar "queued"|"processing"|"done"|"error" yang
 * sudah dikenal ProcessingSteps.jsx) menandai file yang hasil ekstraksinya
 * diambil dari cache per-file (lihat _muat_cache_ekstraksi_pdf di
 * kertas_kerja.py) -- HAMPIR INSTAN, ditampilkan beda supaya user paham
 * kenapa 1 file selesai jauh lebih cepat dari file lain di batch yang sama.
 *
 * Pemakaian:
 *   for await (const event of api.generateKertasKerjaStream(files, clientId, tahun)) {
 *     if (event.type === "progress") { ...update progress per-file... }
 *     if (event.type === "result") { ...hasil final (file_base64 dkk)... }
 *     if (event.type === "error") { ...tampilkan error... }
 *   }
 *
 * @param {File[]} files -- daftar file PDF rekening koran (boleh multi bulan/bank)
 * @param {number|string} clientId -- wajib (dipakai backend utk cache
 *   jalur ekstraksi per-bank & cache hasil ekstraksi per-file, supaya
 *   retry berikutnya dengan file yang sama jauh lebih cepat)
 * @param {number} [tahun] -- opsional, tahun buku kertas kerja (kalau
 *   dikosongkan, backend menebak dari tanggal transaksi -- lihat
 *   tentukan_tahun_dari_gl() di kertas_kerja.py)
 */
export async function* generateKertasKerjaStream(files, clientId, tahun /* optional */) {
  const headers = {};
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const formData = new FormData();
  for (const file of files) formData.append("files", file);
  if (tahun) formData.append("tahun", tahun);

  const res = await fetch(`${API_BASE_URL}/api/client/${clientId}/kertas-kerja/generate/stream`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let batasEvent;
    while ((batasEvent = buffer.indexOf("\n\n")) !== -1) {
      const eventMentah = buffer.slice(0, batasEvent);
      buffer = buffer.slice(batasEvent + 2);

      const baris = eventMentah.split("\n").find((l) => l.startsWith("data: "));
      if (!baris) continue;
      const isiData = baris.slice("data: ".length).trim();

      if (isiData === "[DONE]") return;

      let data;
      try {
        data = JSON.parse(isiData);
      } catch {
        continue; // baris tidak valid JSON, lewati
      }

      yield data;
    }
  }
}

/**
 * unduhFileBase64 -- decode string base64 (mis. `file_base64` dari event
 * "result" generateKertasKerjaStream()) jadi file yang langsung ke-download
 * browser, TANPA request tambahan ke backend (isi file sudah lengkap
 * dikirim lewat event SSE, jadi tidak perlu urlUnduhHasil() terpisah).
 *
 * @param {string} fileBase64
 * @param {string} namaFile -- nama file saat di-download, mis. dari field `nama_file` di event result
 * @param {string} [mimeType] -- default .xlsx (Kertas Kerja selalu Excel)
 */
export function unduhFileBase64(
  fileBase64,
  namaFile,
  mimeType = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
) {
  const byteChars = atob(fileBase64);
  const byteNumbers = new Array(byteChars.length);
  for (let i = 0; i < byteChars.length; i++) byteNumbers[i] = byteChars.charCodeAt(i);
  const byteArray = new Uint8Array(byteNumbers);
  const blob = new Blob([byteArray], { type: mimeType });

  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = namaFile || "Kertas_Kerja_Laporan_Keuangan.xlsx";
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

// ------------------------------------------------------------
// [BARU] AI File Reader -- kirim 1 file (teks/gambar/PDF) + pertanyaan
// bebas ke POST /api/ai-baca-file (lihat main.py::api_ai_baca_file +
// modules/ai_file_reader.py). Backend meneruskan file itu APA ADANYA ke
// Claude API (bukan pipeline akuntansi_ai.py/kertas_kerja.py yang sudah
// ada -- fitur ini berdiri sendiri, tidak mengubah pipeline lain).
// ------------------------------------------------------------

/**
 * aiBacaFile -- upload 1 file + pertanyaan bebas, dapat jawaban dari AI
 * yang langsung "membaca" isi file itu (tanpa parsing manual di frontend
 * ataupun backend).
 *
 * @param {File} file -- file teks (.md/.txt/.csv/.json/.html), gambar
 *   (.png/.jpg/.jpeg/.gif/.webp), atau .pdf
 * @param {string} pertanyaan -- instruksi bebas, mis. "Ringkas dokumen ini"
 * @returns {Promise<{nama_file: string, jawaban: string}>}
 */
export async function aiBacaFile(file, pertanyaan) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("pertanyaan", pertanyaan);
  return request("/api/ai-baca-file", { method: "POST", body: formData });
}

// [BARU] aiBacaBanyakFile -- versi banyak file dalam 1 pertanyaan (mis.
// "bandingkan file A dan B", "rekap semua rekening koran ini") --
// lihat POST /api/ai-baca-banyak-file di main.py +
// ai_file_reader.kirim_banyak_file_ke_ai untuk batasan (limit gambar per
// request, limit payload gabungan 32MB).
/**
 * @param {File[]} files -- boleh campur teks/gambar/PDF
 * @param {string} pertanyaan -- instruksi bebas yang berlaku utk SEMUA file
 * @returns {Promise<{nama_file: string[], jawaban: string}>}
 */
export async function aiBacaBanyakFile(files, pertanyaan) {
  const formData = new FormData();
  for (const file of files) formData.append("files", file);
  formData.append("pertanyaan", pertanyaan);
  return request("/api/ai-baca-banyak-file", { method: "POST", body: formData });
}

// [BARU -- POIN 4] aiBacaFileStream -- versi STREAM dari aiBacaFile, ke
// POST /api/ai-baca-file-stream (lihat main.py::api_ai_baca_file_stream).
//
// BEDA dari generateKertasKerjaStream() di atas: endpoint kertas kerja
// mengirim SSE ("data: {...json...}\n\n" per event terstruktur),
// sedangkan endpoint ini mengirim `text/plain` POLOS -- potongan teks
// jawaban apa adanya, TANPA bungkus JSON/event. Jadi parsing-nya lebih
// sederhana: baca ReadableStream, decode tiap chunk, yield string-nya
// langsung (bukan parse "data: " + JSON.parse seperti stream SSE).
//
// Dipakai di komponen React dengan:
//   for await (const potongan of api.aiBacaFileStream(file, pertanyaan)) {
//     setJawaban((prev) => prev + potongan);
//   }
//
// @param {File} file
// @param {string} pertanyaan
// @returns {AsyncGenerator<string>} potongan teks jawaban, satu per satu
export async function* aiBacaFileStream(file, pertanyaan) {
  const headers = {};
  const token = tokenTersimpan();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const formData = new FormData();
  formData.append("file", file);
  formData.append("pertanyaan", pertanyaan);

  const res = await fetch(`${API_BASE_URL}/api/ai-baca-file-stream`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!res.ok || !res.body) {
    // Endpoint ini balas JSON (HTTPException) kalau gagal SEBELUM stream
    // mulai (400/413/500 -- lihat validasi di main.py, dilakukan sebelum
    // StreamingResponse dibuka) -- baca sebagai JSON di sini, BUKAN
    // sebagai stream teks.
    const detail = await res.json().catch(() => ({}));
    throw new Error((typeof detail.detail === "string" && detail.detail) || detail.message || `The request failed (${res.status}).`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const potongan = decoder.decode(value, { stream: true });
    if (potongan) yield potongan;
  }
}

/** Posting satu jurnal umum (DRAFT -> POSTED). Endpoint lama. */
export function postJurnalEntry(clientId, journalEntryId) {
  return request(`/api/client/${clientId}/journal-entries/${journalEntryId}/post`, { method: "POST" });
}


/**
 * [BARU] Tugas agen Agentic AI 3D disimpan di DATABASE: /api/kantor-tugas (lihat backend/kantor_tugas_route.py).
 * Semua fungsi TIDAK melempar: gagal jaringan -> null (tampilan memakai cadangan localStorage).
 */
async function _kantorTugasFetch(metode, path, body, batasMs = 4000) {
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const kontrol = new AbortController();
    const batas = setTimeout(() => kontrol.abort(), batasMs);
    try {
      const res = await fetch(`${API_BASE_URL}${path}`, { method: metode, headers, body: body ? JSON.stringify(body) : undefined, signal: kontrol.signal });
      const data = await res.json().catch(() => null);
      return { status: res.status, data };
    } finally {
      clearTimeout(batas);
    }
  } catch {
    return null;
  }
}
/** @returns {Promise<Record<string, {halaman: string, sisa_ms: number, mulai_ms_lalu: number}|null>|null>} */
export const kantorTugasDaftar = async () => {
  const r = await _kantorTugasFetch("GET", "/api/kantor-tugas");
  return r && r.status === 200 && r.data && r.data.tugas ? r.data.tugas : null;
};
/** @returns {Promise<"ok"|"gagal"|{bentrok: string}>} */
export const kantorTugasMulai = async (agen, halaman) => {
  const r = await _kantorTugasFetch("PUT", `/api/kantor-tugas/${encodeURIComponent(agen)}`, { halaman });
  if (!r) return "gagal";
  if (r.status === 409) return { bentrok: (r.data && r.data.detail && r.data.detail.pemakai) || "" };
  return r.status === 200 ? "ok" : "gagal";
};
export const kantorTugasSelesai = async (agen) => {
  const r = await _kantorTugasFetch("DELETE", `/api/kantor-tugas/${encodeURIComponent(agen)}`);
  return !!r && r.status === 200;
};

/**
 * [BARU] Perintahkan agen memproses file WhatsApp terbaru sampai Posted (agen berjalan ke meja halaman, bekerja, lalu pulang).
 * @param {string} agen Neo | Atlas | Zeno
 * @param {string} halaman id meja: sales | purchase | journal-entry | bank-cash | other
 * @param {string} klien kode klien (WAJIB)
 * @param {string} [nama] [BARU] nama file yang dipilih (dari daftar file belum diupload); kosong = file terbaru
 * @returns {Promise<{ok: boolean, pesan?: string, klien?: string}>} tidak melempar; gagal jaringan -> {ok:false}
 */
export const kantorProsesFile = async (agen, halaman, klien, nama) => {
  const r = await _kantorTugasFetch("POST", `/api/kantor-tugas/${encodeURIComponent(agen)}/proses-file`, nama ? { halaman, klien, nama_mengandung: nama } : { halaman, klien }, 20000);
  if (!r) return { ok: false, pesan: "Server tidak terjangkau." };
  if (r.status === 200 && r.data) return r.data;
  const detail = r.data && typeof r.data.detail === "string" ? r.data.detail : "";
  return { ok: false, pesan: detail || "Permintaan ditolak server." };
};
/**
 * [ATURAN MUTLAK] Status rapat (meeting) disimpan di DATABASE (/api/kantor-rapat), bukan di browser.
 * @returns {Promise<boolean|null>} true/false = status dari server; null = server tidak terjangkau (jangan ubah apa pun)
 */
export const kantorRapatBaca = async () => {
  const r = await _kantorTugasFetch("GET", "/api/kantor-rapat");
  return r && r.status === 200 && r.data && typeof r.data.aktif === "boolean" ? r.data.aktif : null;
};
/** @returns {Promise<boolean>} true = tersimpan di server */
export const kantorRapatAtur = async (aktif) => {
  const r = await _kantorTugasFetch("PUT", "/api/kantor-rapat", { aktif: !!aktif });
  return !!r && r.status === 200;
};

/** [BARU] Laporan tugas file WhatsApp yang baru selesai (untuk diumumkan Neo). @returns {Promise<Array<{id: string, agen: string, halaman: string, hasil: "ok"|"sebagian"|"gagal", klien: string|null, ringkasan: string, ms_lalu: number}>|null>} */
export const kantorLaporan = async () => {
  const r = await _kantorTugasFetch("GET", "/api/kantor-tugas/laporan?menit=30");
  return r && r.status === 200 && r.data && Array.isArray(r.data.laporan) ? r.data.laporan : null;
};

/**
 * [BARU] catatGiliranLokal -- laporkan giliran yang ditangani kode frontend (bukan lewat /api/chat/stream) ke memori AI di DB,
 * supaya AI di giliran berikutnya tahu apa yang barusan Neo tanyakan/katakan ("Diupload ke halaman mana?", "Lanjut?").
 * Fire-and-forget: tidak pernah melempar dan tidak menahan suara.
 * @param {string} ucapan -- ucapan pengguna
 * @param {string} jawaban -- kalimat yang Neo ucapkan sebagai balasan lokal
 * @param {string} [sesiId]
 * @param {string} [agen] [BARU] agen yang berbicara (neo | atlas | zeno) -- giliran dicatat atas namanya, bukan atas nama Neo
 */
export const catatGiliranLokal = (ucapan, jawaban, sesiId = "", agen = "") => {
  try {
    const headers = { "Content-Type": "application/json" };
    const token = tokenTersimpan();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    void fetch(`${API_BASE_URL}/api/ai-memory/local-turn`, {
      method: "POST",
      headers,
      keepalive: true,
      body: JSON.stringify({ ucapan: String(ucapan || "").slice(0, 2000), jawaban: String(jawaban || "").slice(0, 4000), sesi_id: sesiId || null, agen: agen || null }),
    }).catch(() => {});
  } catch {
    /* memori hanya pelengkap: gagal = abaikan */
  }
};

/** [BARU] File WhatsApp yang tersimpan tapi belum berhasil diupload/diposting, terbaru dulu. @returns {Promise<Array<{nama: string, lisan: string, menit_lalu: number, status: string}>|null>} null = server tidak terjangkau */
export const kantorFileBelumDiupload = async () => {
  const r = await _kantorTugasFetch("GET", "/api/kantor-tugas/file-belum-diupload", undefined, 8000);
  return r && r.status === 200 && r.data && Array.isArray(r.data.file) ? r.data.file : null;
};