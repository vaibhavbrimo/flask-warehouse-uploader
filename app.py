import os
from datetime import datetime
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
from werkzeug.utils import secure_filename

load_dotenv()

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024 * 1024

def resolve_upload_folder() -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__))

    warehouse_env = os.getenv('WAREHOUSE_DATA_DIR', '').strip()
    if warehouse_env and os.path.exists(warehouse_env):
        return warehouse_env

    upload_env = os.getenv('UPLOAD_FOLDER', '').strip()
    if upload_env and os.path.isabs(upload_env):
        return upload_env

    if os.path.exists('/opt/airflow/dags/data'):
        return '/opt/airflow/dags/data'

    for rel_path in (
        os.path.join('..', 'px_warehouse', 'px_warehouse', 'dags', 'data'),
        os.path.join('..', 'px_warehouse', 'dags', 'data'),
        os.path.join('..', 'warehouse', 'dags', 'data'),
    ):
        candidate = os.path.abspath(os.path.join(base_dir, rel_path))
        if os.path.exists(candidate):
            return candidate

    if upload_env:
        return os.path.abspath(os.path.join(base_dir, upload_env))
    return os.path.join(base_dir, 'uploads')


UPLOAD_FOLDER = resolve_upload_folder()
WAREHOUSE_DATA_DIR = UPLOAD_FOLDER
os.makedirs(WAREHOUSE_DATA_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {'.csv', '.xlsx', '.xls', '.xlsb'}

SOURCES_CONFIG = {
    'gokwik': {
        'name': 'Gokwik',
        'prefix': 'gokwik',
        'subfolder': 'gokwik_reports',
        'dag_id': 'etl_gokwik_csv_to_bronze'
    },
    'flipkart': {
        'name': 'Flipkart Warehouse',
        'prefix': 'flipkart',
        'subfolder': 'flipkart_reports',
        'dag_id': 'etl_flipkart_csv_to_bronze'
    },
    'shopify': {
        'name': 'Shopify Sales Master',
        'prefix': 'shopify',
        'subfolder': 'shopify_reports',
        'dag_id': 'etl_shopify_to_bronze'
    },
    'sales_master_wo_d2c': {
        'name': 'Sales Master (Wo D2C)',
        'prefix': 'sales_master_wo_d2c',
        'subfolder': 'sales_master_wo_d2c_reports',
        'dag_id': 'etl_wo_d2c_to_bronze'
    }
}


@app.route('/')
def index():
    initial_source = request.args.get('source', 'gokwik').lower()
    if initial_source not in SOURCES_CONFIG:
        initial_source = 'gokwik'
    return render_template('index.html', initial_source=initial_source)


@app.route('/gokwik')
def gokwik_view():
    return render_template('index.html', initial_source='gokwik')


@app.route('/flipkart')
def flipkart_view():
    return render_template('index.html', initial_source='flipkart')


@app.route('/shopify')
def shopify_view():
    return render_template('index.html', initial_source='shopify')


@app.route('/sales_master_wo_d2c')
@app.route('/sales-master-wo-d2c')
def sales_master_wo_d2c_view():
    return render_template('index.html', initial_source='sales_master_wo_d2c')


@app.route('/upload', methods=['POST'])
@app.route('/upload/<source>', methods=['POST'])
def upload_file(source=None):
    if not source:
        source = request.form.get('source', request.args.get('source', 'gokwik')).lower()
    else:
        source = source.lower()

    if source not in SOURCES_CONFIG:
        return jsonify({'success': False, 'message': f'Invalid upload source: {source}'}), 400

    source_info = SOURCES_CONFIG[source]

    files = request.files.getlist('file')
    if not files or all(f.filename == '' for f in files):
        return jsonify({'success': False, 'message': 'No file selected.'}), 400

    try:
        saved_files = []
        rejected_files = []

        target_dir = os.path.join(WAREHOUSE_DATA_DIR, source_info['subfolder'])
        os.makedirs(target_dir, exist_ok=True)

        timestamp_base = datetime.now().strftime('%Y%m%d_%H%M%S')

        for i, file in enumerate(files):
            if not file or file.filename == '':
                continue
            _, ext = os.path.splitext(file.filename.lower())
            if ext not in ALLOWED_EXTENSIONS:
                rejected_files.append(f"{file.filename} (unsupported format)")
                continue

            try:
                safe_filename = secure_filename(file.filename) or f"upload{ext}"
                prefix = source_info['prefix']
                new_filename = f"{prefix}_{timestamp_base}_{i+1}_{safe_filename}" if len(files) > 1 else f"{prefix}_{timestamp_base}_{safe_filename}"
                warehouse_dest = os.path.join(target_dir, new_filename)
                file.save(warehouse_dest)
                saved_files.append(new_filename)
                print(f"[{source.upper()}] File saved successfully: {warehouse_dest}")
            except Exception as e:
                rejected_files.append(f"{file.filename} (error: {e})")

        if not saved_files:
            return jsonify({'success': False, 'message': f"Failed to upload files: {', '.join(rejected_files)}"}), 400

        if len(saved_files) == 1:
            msg = f"File successfully uploaded: {saved_files[0]}"
        else:
            msg = f"{len(saved_files)} files successfully uploaded: {', '.join(saved_files)}"
        if rejected_files:
            msg += f" (Skipped: {', '.join(rejected_files)})"

        return jsonify({
            'success': True,
            'source': source,
            'source_name': source_info['name'],
            'message': msg,
            'filenames': saved_files,
            'filename': saved_files[0]
        })

    except Exception as e:
        print(f"Error saving upload: {e}")
        return jsonify({'success': False, 'message': f'Upload failed: {str(e)}'}), 500


if __name__ == '__main__':
    port = int(os.getenv('FLASK_PORT', '5000'))
    is_dev = os.getenv('FLASK_ENV', 'production').lower() == 'development'
    print(f"Server started on http://0.0.0.0:{port} | Upload dir: {WAREHOUSE_DATA_DIR}")
    app.run(debug=is_dev, port=port, host="0.0.0.0")
