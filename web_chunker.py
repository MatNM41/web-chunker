import os
import json
import subprocess
import re
import tempfile
from pathlib import Path
from datetime import datetime
from collections import OrderedDict
from http.server import HTTPServer, BaseHTTPRequestHandler

# ========== ФУНКЦИИ ЧАНКЕРА ==========

def extract_text_pdf_docker(input_path):
    """Извлекает текст из PDF через Docker"""
    input_abs = os.path.abspath(input_path)
    input_dir = os.path.dirname(input_abs)
    filename = os.path.basename(input_abs)
    
    check_cmd = ["docker", "images", "-q", "pdf-extractor"]
    result = subprocess.run(check_cmd, capture_output=True, text=True, encoding='utf-8')
    
    if not result.stdout.strip():
        print("Создание образа Docker...")
        dockerfile = """FROM alpine:latest
RUN apk add --no-cache poppler-utils
ENTRYPOINT ["pdftotext"]
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.Dockerfile', delete=False) as f:
            f.write(dockerfile)
            dockerfile_path = f.name
        
        try:
            build_cmd = [
                "docker", "build", "-t", "pdf-extractor",
                "-f", dockerfile_path,
                os.path.dirname(dockerfile_path)
            ]
            subprocess.run(build_cmd, capture_output=True, text=True, timeout=120)
        finally:
            os.unlink(dockerfile_path)
    
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{input_dir}:/data",
        "pdf-extractor",
        "-layout",
        "/data/" + filename,
        "-"
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=180)
        
        if result.returncode == 0:
            text = None
            for encoding in ['utf-8', 'cp1251', 'cp866', 'koi8-r']:
                try:
                    text = result.stdout.decode(encoding)
                    if text and len(text) > 100:
                        break
                except:
                    continue
            return text if text and text.strip() else None
        return None
    except Exception as e:
        print(f"Ошибка Docker: {e}")
        return None

def extract_text_txt(file_path):
    """Читает текстовый файл"""
    try:
        with open(file_path, 'rb') as f:
            raw = f.read()
        for enc in ['utf-8', 'cp1251', 'cp866']:
            try:
                text = raw.decode(enc)
                if text and len(text.strip()) > 10:
                    return text
            except:
                continue
    except Exception as e:
        print(f"Ошибка чтения TXT: {e}")
    return None

def extract_meaningful_phrases(text):
    """Извлекает значимые фразы"""
    elements = set()
    
    patterns = [
        r'\d{1,2}\s+(?:январ[ья]|феврал[ья]|март[а]?|апрел[ья]|ма[йя]|июн[ья]|июл[ья]|август[а]?|сентябр[ья]|октябр[ья]|ноябр[ья]|декабр[ья])\s+\d{4}\s*(?:год[а]?|г\.)?',
        r'\b\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})\b',
        r'\d{4}\s*(?:год[а]?|г\.|гг\.)?',
        r'\d{4}\s*[–\-]\s*\d{4}',
        r'[«"][А-ЯЁ][^«»"]{3,}[»"]',
        r'Советский\s+Союз|СССР|Российская\s+Федераци[яи]|Росси[яи]',
        r'Удмурт(?:и[яи]|ской|ия)|Ижевск[аеу]?|Москв[аые]',
        r'г\.\s*[А-ЯЁ][а-яё]+',
        r'ул\.\s*[А-ЯЁ][а-яё]+',
        r'[А-ЯЁ][а-яё]+\s+[А-ЯЁ][а-яё]+(?:\s+[А-ЯЁ][а-яё]+)?',
        r'Правительство\s+(?:России|Удмуртии|РФ)|Государственный\s+Совет',
        r'ГКЧП|СНГ|ООН|НАТО|ЕС|БРИКС',
        r'Великая\s+Побед[аы]|День\s+Побед[аы]',
        r'железный\s+занавес|холодная\s+война',
        r'Новый\s+год|Рождество|юбилей|столетие',
        r'\d+[\s]*(?:миллион|миллиард|тысяч|процент|рубл[еяй]|млрд|млн)',
        r'бюджет|финансирование|строительство|ремонт|реконструкци[яи]',
        r'выбор[аы]|голосование|референдум',
        r'СВО|спецопераци[яи]|мобилизаци[яи]',
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        for match in matches:
            match = match.strip()
            if 3 <= len(match) <= 80 and not re.match(r'^[\d\s.,;:!?\-()]+$', match):
                elements.add(match)
    
    final = []
    elements_list = sorted(list(elements), key=len, reverse=True)
    for elem in elements_list:
        if not any(elem.lower() in e.lower() and len(elem) < len(e) for e in final):
            final.append(elem)
    
    return final[:50]

def process_text_to_chunks(text):
    """Обрабатывает текст в чанки"""
    all_elements = extract_meaningful_phrases(text)
    
    blocks = text.split('\n\n')
    if len(blocks) < 2:
        blocks = [text]
    
    aggregated = OrderedDict()
    
    for block in blocks:
        block = block.strip()
        if len(block) < 20:
            continue
        
        lines = block.split('\n')
        title = lines[0].strip() if lines else ""
        
        if not title or len(title) < 10:
            title = block[:80].rsplit(' ', 1)[0] + '...' if len(block) > 80 else block
        
        cleaned = re.sub(r'[^\s\wа-яёА-ЯЁa-zA-Z0-9.,!?;:()\-"«»„"№%@#$&*+=/]', '', block, flags=re.IGNORECASE)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        
        block_elements = [e for e in all_elements if e.lower() in cleaned.lower()]
        
        if title in aggregated:
            aggregated[title]['content'] += ' ' + cleaned
            existing = set(aggregated[title]['elements'])
            existing.update(block_elements)
            aggregated[title]['elements'] = list(existing)
        else:
            aggregated[title] = {
                'content': cleaned,
                'elements': block_elements
            }
    
    chunks = []
    for i, (theme, data) in enumerate(aggregated.items(), 1):
        content = data['content'][:500]
        if len(content) >= 500:
            content = content.rsplit(' ', 1)[0] + '...'
        
        chunks.append({
            'id': i,
            'theme': theme[:80],
            'content': content,
            'elements': data['elements'][:30],
            'elements_count': len(data['elements'])
        })
    
    return chunks

# ========== HTML ==========

def get_html():
    return '''<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Газетный чанкер</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: Arial, sans-serif; background: #f0f0f0; padding: 20px; }
        .container { max-width: 1200px; margin: 0 auto; background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
        h1 { color: #333; margin-bottom: 20px; }
        .upload-area { border: 2px dashed #ccc; padding: 30px; text-align: center; margin-bottom: 20px; border-radius: 8px; cursor: pointer; }
        .upload-area:hover { border-color: #4CAF50; background: #f8f8f8; }
        input[type="file"] { display: none; }
        button { padding: 10px 20px; border: none; border-radius: 4px; cursor: pointer; font-size: 14px; margin: 5px; }
        .btn-process { background: #4CAF50; color: white; }
        .btn-process:disabled { background: #ccc; cursor: not-allowed; }
        .btn-clear { background: #f44336; color: white; }
        .btn-download { background: #2196F3; color: white; }
        .file-list { margin-bottom: 20px; }
        .file-item { background: #f8f8f8; padding: 10px; margin-bottom: 5px; border-radius: 4px; display: flex; justify-content: space-between; align-items: center; }
        .remove-btn { background: #ff6b6b; color: white; border: none; padding: 5px 10px; border-radius: 3px; cursor: pointer; }
        .progress { display: none; margin-bottom: 20px; padding: 10px; background: #e3f2fd; border-radius: 4px; }
        .results { display: none; margin-top: 20px; }
        .results-summary { background: #e8f5e9; padding: 15px; border-radius: 4px; margin-bottom: 15px; }
        .chunk { background: #fafafa; border: 1px solid #e0e0e0; padding: 15px; margin-bottom: 10px; border-radius: 4px; }
        .chunk-theme { color: #333; font-weight: bold; margin-bottom: 10px; }
        .chunk-content { color: #555; line-height: 1.5; margin-bottom: 10px; }
        .chunk-elements { display: flex; flex-wrap: wrap; gap: 5px; }
        .element-tag { background: #e3f2fd; color: #1976D2; padding: 3px 8px; border-radius: 12px; font-size: 12px; }
        .tabs { display: flex; gap: 10px; margin-bottom: 20px; border-bottom: 2px solid #e0e0e0; padding-bottom: 10px; }
        .tab { padding: 10px 20px; cursor: pointer; border-radius: 4px 4px 0 0; background: #f0f0f0; border: none; }
        .tab.active { background: #4CAF50; color: white; }
        .tab-content { display: none; }
        .tab-content.active { display: block; }
        pre { background: #f4f4f4; padding: 15px; border-radius: 4px; font-size: 12px; max-height: 500px; overflow: auto; }
        .debug { background: #fff3cd; padding: 10px; margin: 10px 0; border-radius: 4px; font-size: 12px; }
    </style>
</head>
<body>
    <div class="container">
        <h1>📰 Газетный чанкер</h1>
        
        <form id="uploadForm" enctype="multipart/form-data">
            <div class="upload-area" id="dropZone">
                <p>📁 Перетащите файлы сюда или кликните для выбора</p>
                <p style="color: #999; font-size: 14px;">Поддерживаются PDF, TXT, RTF</p>
                <input type="file" id="fileInput" name="files" multiple accept=".pdf,.txt,.rtf">
            </div>
            
            <div class="file-list" id="fileList"></div>
            
            <button type="button" class="btn-process" id="processBtn" onclick="processFiles()" disabled>
                ⚙️ Обработать выбранные файлы
            </button>
            <button type="button" class="btn-clear" onclick="clearFiles()">
                🗑️ Очистить
            </button>
        </form>
        
        <div class="progress" id="progress">
            <span id="progressText"></span>
        </div>
        
        <div class="debug" id="debug" style="display:none;"></div>
        
        <div class="results" id="results">
            <div class="results-summary" id="resultsSummary"></div>
            
            <div class="tabs">
                <button class="tab active" onclick="showTab('chunks')">📄 Чанки</button>
                <button class="tab" onclick="showTab('json')">📋 JSON</button>
            </div>
            
            <div class="tab-content active" id="tabChunks"></div>
            <div class="tab-content" id="tabJson"></div>
            
            <button class="btn-download" onclick="downloadJSON()">📥 Скачать JSON</button>
            <button class="btn-download" onclick="downloadTXT()">📥 Скачать TXT</button>
        </div>
    </div>

    <script>
        let selectedFiles = [];
        let currentResult = null;
        
        document.getElementById('dropZone').addEventListener('click', () => document.getElementById('fileInput').click());
        
        document.getElementById('dropZone').addEventListener('dragover', (e) => {
            e.preventDefault();
            e.target.style.borderColor = '#4CAF50';
        });
        
        document.getElementById('dropZone').addEventListener('dragleave', (e) => {
            e.target.style.borderColor = '#ccc';
        });
        
        document.getElementById('dropZone').addEventListener('drop', (e) => {
            e.preventDefault();
            e.target.style.borderColor = '#ccc';
            addFiles(e.dataTransfer.files);
        });
        
        document.getElementById('fileInput').addEventListener('change', (e) => {
            addFiles(e.target.files);
        });
        
        function addFiles(newFiles) {
            for (let file of newFiles) {
                const ext = file.name.split('.').pop().toLowerCase();
                if (['pdf', 'txt', 'rtf'].includes(ext)) {
                    if (!selectedFiles.find(f => f.name === file.name && f.size === file.size)) {
                        selectedFiles.push(file);
                    }
                }
            }
            updateFileList();
        }
        
        function updateFileList() {
            const list = document.getElementById('fileList');
            const btn = document.getElementById('processBtn');
            
            if (selectedFiles.length === 0) {
                list.innerHTML = '';
                btn.disabled = true;
                return;
            }
            
            list.innerHTML = selectedFiles.map((f, i) => 
                '<div class="file-item">' +
                '<span>📄 ' + f.name + ' (' + formatSize(f.size) + ')</span>' +
                '<button class="remove-btn" onclick="removeFile(' + i + ')">✕</button>' +
                '</div>'
            ).join('');
            
            btn.disabled = false;
        }
        
        function removeFile(index) {
            selectedFiles.splice(index, 1);
            updateFileList();
        }
        
        function clearFiles() {
            selectedFiles = [];
            currentResult = null;
            updateFileList();
            document.getElementById('results').style.display = 'none';
            document.getElementById('progress').style.display = 'none';
            document.getElementById('debug').style.display = 'none';
        }
        
        function formatSize(bytes) {
            if (bytes < 1024) return bytes + ' B';
            if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
            return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
        }
        
        async function processFiles() {
            if (selectedFiles.length === 0) return;
            
            const progress = document.getElementById('progress');
            const progressText = document.getElementById('progressText');
            const results = document.getElementById('results');
            const debug = document.getElementById('debug');
            
            progress.style.display = 'block';
            results.style.display = 'none';
            debug.style.display = 'none';
            
            progressText.textContent = '⏳ Отправка файлов...';
            
            const formData = new FormData();
            selectedFiles.forEach(f => formData.append('files', f));
            
            // Покажем что отправляем
            console.log('Отправляем файлов:', selectedFiles.length);
            
            try {
                const response = await fetch('/process', {
                    method: 'POST',
                    body: formData
                });
                
                const result = await response.json();
                console.log('Ответ сервера:', result);
                
                // Показываем отладку
                debug.style.display = 'block';
                debug.innerHTML = '<strong>Отладка:</strong><br>' +
                    'Статус: ' + response.status + '<br>' +
                    'Файлов получено: ' + (result.files_received || 0) + '<br>' +
                    'Файлов обработано: ' + (result.files_processed || 0) + '<br>' +
                    'Ошибка: ' + (result.error || 'нет') + '<br>' +
                    'Отладочная информация: ' + JSON.stringify(result.debug || {});
                
                if (result.error) {
                    progressText.textContent = '❌ ' + result.error;
                    setTimeout(() => progress.style.display = 'none', 3000);
                    return;
                }
                
                currentResult = result;
                displayResults(result);
                
                progressText.textContent = '✅ Обработка завершена!';
                setTimeout(() => progress.style.display = 'none', 2000);
                
            } catch (error) {
                console.error('Ошибка:', error);
                progressText.textContent = '❌ Ошибка соединения: ' + error.message;
                setTimeout(() => progress.style.display = 'none', 3000);
            }
        }
        
        function displayResults(data) {
            const summary = document.getElementById('resultsSummary');
            const tabChunks = document.getElementById('tabChunks');
            const tabJson = document.getElementById('tabJson');
            
            summary.innerHTML = '<strong>📊 Результаты</strong><br>' +
                'Файлов: ' + data.files_processed + '<br>' +
                'Чанков: ' + data.total_chunks + '<br>' +
                'Элементов: ' + data.total_elements;
            
            let html = '';
            for (const [filename, fileData] of Object.entries(data.results || {})) {
                html += '<h3>📄 ' + filename + '</h3>';
                
                if (fileData.chunks) {
                    fileData.chunks.forEach(chunk => {
                        html += '<div class="chunk">' +
                            '<div class="chunk-theme">#' + chunk.id + ' ' + esc(chunk.theme) + '</div>' +
                            '<div class="chunk-content">' + esc(chunk.content) + '</div>' +
                            '<div class="chunk-elements">' +
                            (chunk.elements || []).map(e => '<span class="element-tag">' + esc(e) + '</span>').join('') +
                            '</div></div>';
                    });
                }
            }
            
            tabChunks.innerHTML = html || '<p>Нет данных для отображения</p>';
            tabJson.innerHTML = '<pre>' + esc(JSON.stringify(data, null, 2)) + '</pre>';
            results.style.display = 'block';
        }
        
        function showTab(name) {
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
            
            if (name === 'chunks') {
                document.querySelectorAll('.tab')[0].classList.add('active');
                document.getElementById('tabChunks').classList.add('active');
            } else {
                document.querySelectorAll('.tab')[1].classList.add('active');
                document.getElementById('tabJson').classList.add('active');
            }
        }
        
        function downloadJSON() {
            if (!currentResult) return;
            const blob = new Blob([JSON.stringify(currentResult, null, 2)], {type: 'application/json'});
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = 'chunks.json';
            a.click();
        }
        
        function downloadTXT() {
            if (!currentResult) return;
            let txt = '';
            for (const [fn, fd] of Object.entries(currentResult.results || {})) {
                txt += 'Файл: ' + fn + '\\n' + '='.repeat(50) + '\\n\\n';
                (fd.chunks || []).forEach(c => {
                    txt += 'ЧАНК ' + c.id + '\\n';
                    txt += 'Тема: ' + c.theme + '\\n';
                    txt += 'Текст: ' + c.content + '\\n';
                    txt += 'Элементы: ' + (c.elements || []).join(', ') + '\\n';
                    txt += '-'.repeat(30) + '\\n';
                });
            }
            const blob = new Blob([txt], {type: 'text/plain'});
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = 'chunks.txt';
            a.click();
        }
        
        function esc(s) {
            const d = document.createElement('div');
            d.textContent = s;
            return d.innerHTML;
        }
    </script>
</body>
</html>'''

# ========== HTTP СЕРВЕР ==========

TEMP_DIR = os.path.join(tempfile.gettempdir(), 'newspaper_chunker')
os.makedirs(TEMP_DIR, exist_ok=True)

class ChunkerHandler(BaseHTTPRequestHandler):
    
    def do_GET(self):
        if self.path == '/' or self.path == '/index.html':
            self.send_response(200)
            self.send_header('Content-type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(get_html().encode('utf-8'))
        else:
            self.send_error(404)
    
    def do_POST(self):
        if self.path == '/process':
            debug_info = {}
            
            try:
                content_type = self.headers.get('Content-Type', '')
                debug_info['content_type'] = content_type
                
                content_length = int(self.headers.get('Content-Length', 0))
                debug_info['content_length'] = content_length
                
                body = self.rfile.read(content_length)
                debug_info['body_size'] = len(body)
                
                # Парсим multipart
                files_data = []
                
                if 'boundary=' in content_type:
                    boundary = content_type.split('boundary=')[1].strip()
                    if boundary.startswith('"') and boundary.endswith('"'):
                        boundary = boundary[1:-1]
                    
                    debug_info['boundary'] = boundary
                    
                    # Разделяем части
                    boundary_bytes = boundary.encode()
                    parts = body.split(b'--' + boundary_bytes)
                    debug_info['parts_count'] = len(parts)
                    
                    for idx, part in enumerate(parts):
                        if b'Content-Disposition' not in part:
                            continue
                        
                        # Находим разделитель заголовков и содержимого
                        header_end = part.find(b'\r\n\r\n')
                        if header_end == -1:
                            debug_info[f'part_{idx}'] = 'no header end'
                            continue
                        
                        headers = part[:header_end].decode('utf-8', errors='ignore')
                        content = part[header_end + 4:]
                        
                        # Убираем завершающий \r\n
                        if content.endswith(b'\r\n'):
                            content = content[:-2]
                        
                        # Проверяем наличие filename
                        if 'filename=' in headers:
                            fn_match = re.search(r'filename="([^"]+)"', headers)
                            if fn_match:
                                filename = fn_match.group(1)
                                files_data.append((filename, content))
                                debug_info[f'file_{len(files_data)}'] = f'{filename} ({len(content)} bytes)'
                
                debug_info['files_found'] = len(files_data)
                
                if not files_data:
                    self.send_json({
                        'error': 'Файлы не найдены в запросе',
                        'debug': debug_info
                    })
                    return
                
                # Обрабатываем файлы
                results = {}
                total_chunks = 0
                total_elements = 0
                
                for filename, file_content in files_data:
                    temp_path = os.path.join(TEMP_DIR, filename)
                    with open(temp_path, 'wb') as f:
                        f.write(file_content)
                    
                    try:
                        ext = os.path.splitext(filename)[1].lower()
                        debug_info[f'processing_{filename}'] = f'ext={ext}, size={len(file_content)}'
                        
                        if ext == '.pdf':
                            print(f"Извлечение текста из PDF: {filename}")
                            text = extract_text_pdf_docker(temp_path)
                        elif ext in ['.txt', '.rtf']:
                            print(f"Чтение текстового файла: {filename}")
                            text = extract_text_txt(temp_path)
                        else:
                            debug_info[f'skip_{filename}'] = f'unsupported format {ext}'
                            continue
                        
                        if text and len(text.strip()) > 50:
                            print(f"Обработка текста ({len(text)} символов)...")
                            chunks = process_text_to_chunks(text)
                            
                            results[filename] = {
                                'chunks': chunks,
                                'total_chunks': len(chunks),
                                'total_elements': sum(c['elements_count'] for c in chunks)
                            }
                            
                            total_chunks += len(chunks)
                            total_elements += sum(c['elements_count'] for c in chunks)
                            print(f"  ✓ Создано {len(chunks)} чанков")
                        else:
                            debug_info[f'notext_{filename}'] = f'text len: {len(text) if text else 0}'
                    
                    finally:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)
                
                self.send_json({
                    'files_received': len(files_data),
                    'files_processed': len(results),
                    'total_chunks': total_chunks,
                    'total_elements': total_elements,
                    'results': results,
                    'debug': debug_info
                })
                
            except Exception as e:
                print(f"Ошибка: {e}")
                self.send_json({
                    'error': str(e),
                    'debug': debug_info
                })
        else:
            self.send_error(404)
    
    def send_json(self, data):
        self.send_response(200)
        self.send_header('Content-type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))
    
    def log_message(self, format, *args):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]}")

def main():
    port = 5000
    
    print("=" * 60)
    print("  ГАЗЕТНЫЙ ЧАНКЕР - ВЕБ-ИНТЕРФЕЙС (DEBUG)")
    print("=" * 60)
    print(f"Сервер: http://localhost:{port}")
    print("Ctrl+C для остановки\n")
    
    server = HTTPServer(('0.0.0.0', port), ChunkerHandler)
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен")
        server.server_close()

if __name__ == '__main__':
    main()