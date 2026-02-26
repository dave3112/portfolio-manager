from flask import Flask, render_template, request, jsonify, redirect, url_for, send_file, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import yfinance as yf
import io
import os
import json
import time
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors as rl_colors
from reportlab.lib.units import cm

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///portfolio.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'portfolio-manager-secret-2024'

db = SQLAlchemy(app)

# --- Price cache (5 Minuten) ---
_price_cache = {}
_cache_timestamps = {}
CACHE_DURATION = 300


# --- Datenbankmodell ---
class Position(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    ticker = db.Column(db.String(20), nullable=False)
    asset_type = db.Column(db.String(20), nullable=False)  # Aktie, Rohstoff, Krypto
    quantity = db.Column(db.Float, nullable=False)
    avg_buy_price = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(5), default='USD')
    broker = db.Column(db.String(100), default='')
    notes = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# --- Preisabruf ---
def get_price(ticker: str) -> float | None:
    now = time.time()
    if ticker in _price_cache and (now - _cache_timestamps.get(ticker, 0)) < CACHE_DURATION:
        return _price_cache[ticker]
    try:
        data = yf.Ticker(ticker)
        hist = data.history(period="5d")
        if not hist.empty:
            price = float(hist['Close'].iloc[-1])
            _price_cache[ticker] = price
            _cache_timestamps[ticker] = now
            return price
    except Exception as e:
        print(f"Preisfehler {ticker}: {e}")
    return _price_cache.get(ticker)


def get_portfolio_data():
    positions = Position.query.all()
    portfolio = []
    total_value = 0.0
    total_cost = 0.0

    for pos in positions:
        current_price = get_price(pos.ticker)
        cost_basis = pos.quantity * pos.avg_buy_price

        if current_price is not None:
            market_value = pos.quantity * current_price
            pnl = market_value - cost_basis
            pnl_pct = (pnl / cost_basis * 100) if cost_basis > 0 else 0.0
            price_available = True
        else:
            market_value = cost_basis
            pnl = 0.0
            pnl_pct = 0.0
            price_available = False

        total_value += market_value
        total_cost += cost_basis

        portfolio.append({
            'id': pos.id,
            'name': pos.name,
            'ticker': pos.ticker,
            'asset_type': pos.asset_type,
            'quantity': pos.quantity,
            'avg_buy_price': pos.avg_buy_price,
            'current_price': current_price,
            'currency': pos.currency,
            'cost_basis': cost_basis,
            'market_value': market_value,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'broker': pos.broker,
            'notes': pos.notes,
            'price_available': price_available,
        })

    return portfolio, total_value, total_cost


# --- Routen ---
@app.route('/')
def dashboard():
    portfolio, total_value, total_cost = get_portfolio_data()
    total_pnl = total_value - total_cost
    total_pnl_pct = (total_pnl / total_cost * 100) if total_cost > 0 else 0.0

    # Allokation nach Typ
    allocation_by_type = {}
    for pos in portfolio:
        atype = pos['asset_type']
        allocation_by_type[atype] = allocation_by_type.get(atype, 0) + pos['market_value']

    # Allokation nach Broker
    allocation_by_broker = {}
    for pos in portfolio:
        broker = pos['broker'] or 'Sonstige'
        allocation_by_broker[broker] = allocation_by_broker.get(broker, 0) + pos['market_value']

    # Top 5 Positionen nach Wert
    top_positions = sorted(portfolio, key=lambda x: x['market_value'], reverse=True)[:5]

    return render_template(
        'dashboard.html',
        portfolio=portfolio,
        total_value=total_value,
        total_cost=total_cost,
        total_pnl=total_pnl,
        total_pnl_pct=total_pnl_pct,
        allocation_by_type=json.dumps(allocation_by_type),
        allocation_by_broker=json.dumps(allocation_by_broker),
        top_positions=top_positions,
        num_positions=len(portfolio),
    )


@app.route('/positions')
def positions():
    portfolio, total_value, total_cost = get_portfolio_data()
    total_pnl = total_value - total_cost
    return render_template(
        'positions.html',
        portfolio=portfolio,
        total_value=total_value,
        total_pnl=total_pnl,
    )


@app.route('/positions/add', methods=['GET', 'POST'])
def add_position():
    if request.method == 'POST':
        try:
            pos = Position(
                name=request.form['name'].strip(),
                ticker=request.form['ticker'].strip().upper(),
                asset_type=request.form['asset_type'],
                quantity=float(request.form['quantity'].replace(',', '.')),
                avg_buy_price=float(request.form['avg_buy_price'].replace(',', '.')),
                currency=request.form.get('currency', 'USD'),
                broker=request.form.get('broker', '').strip(),
                notes=request.form.get('notes', '').strip(),
            )
            db.session.add(pos)
            db.session.commit()
            flash(f'Position "{pos.name}" wurde hinzugefuegt.', 'success')
            return redirect(url_for('positions'))
        except ValueError as e:
            flash(f'Eingabefehler: Bitte Zahlen korrekt eingeben.', 'danger')
    return render_template('position_form.html', position=None, action='Hinzufuegen')


@app.route('/positions/edit/<int:pos_id>', methods=['GET', 'POST'])
def edit_position(pos_id):
    pos = db.session.get(Position, pos_id) or db.session.get(Position, pos_id)
    if pos is None:
        flash('Position nicht gefunden.', 'danger')
        return redirect(url_for('positions'))

    if request.method == 'POST':
        try:
            pos.name = request.form['name'].strip()
            pos.ticker = request.form['ticker'].strip().upper()
            pos.asset_type = request.form['asset_type']
            pos.quantity = float(request.form['quantity'].replace(',', '.'))
            pos.avg_buy_price = float(request.form['avg_buy_price'].replace(',', '.'))
            pos.currency = request.form.get('currency', 'USD')
            pos.broker = request.form.get('broker', '').strip()
            pos.notes = request.form.get('notes', '').strip()
            db.session.commit()
            flash(f'Position "{pos.name}" wurde aktualisiert.', 'success')
            return redirect(url_for('positions'))
        except ValueError:
            flash('Eingabefehler: Bitte Zahlen korrekt eingeben.', 'danger')
    return render_template('position_form.html', position=pos, action='Bearbeiten')


@app.route('/positions/delete/<int:pos_id>', methods=['POST'])
def delete_position(pos_id):
    pos = db.session.get(Position, pos_id)
    if pos:
        name = pos.name
        db.session.delete(pos)
        db.session.commit()
        flash(f'Position "{name}" wurde geloescht.', 'warning')
    return redirect(url_for('positions'))


@app.route('/reports')
def reports():
    portfolio, total_value, total_cost = get_portfolio_data()
    total_pnl = total_value - total_cost
    total_pnl_pct = (total_pnl / total_cost * 100) if total_cost > 0 else 0.0

    # Bestes / schlechtestes Asset
    if portfolio:
        best = max(portfolio, key=lambda x: x['pnl_pct'])
        worst = min(portfolio, key=lambda x: x['pnl_pct'])
    else:
        best = worst = None

    return render_template(
        'reports.html',
        portfolio=portfolio,
        total_value=total_value,
        total_cost=total_cost,
        total_pnl=total_pnl,
        total_pnl_pct=total_pnl_pct,
        best=best,
        worst=worst,
        now=datetime.now(),
    )


# --- API ---
@app.route('/api/refresh')
def api_refresh():
    _price_cache.clear()
    _cache_timestamps.clear()
    return jsonify({'status': 'ok', 'message': 'Cache geleert'})


@app.route('/api/price/<ticker>')
def api_price(ticker):
    price = get_price(ticker.upper())
    return jsonify({'ticker': ticker.upper(), 'price': price})


# --- Exports ---
@app.route('/export/excel')
def export_excel():
    portfolio, total_value, total_cost = get_portfolio_data()
    total_pnl = total_value - total_cost

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Portfolio'

    dark_blue = '0f3460'
    light_gray = 'f2f4f8'

    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill('solid', fgColor=dark_blue)
    center = Alignment(horizontal='center', vertical='center')

    headers = ['Name', 'Ticker', 'Typ', 'Menge', 'Einstandspreis',
               'Aktueller Kurs', 'Marktwert', 'Einstand (Gesamt)',
               'G&V (abs.)', 'G&V (%)', 'Waehrung', 'Broker', 'Notizen']

    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center

    for i, pos in enumerate(portfolio, 2):
        row_fill = PatternFill('solid', fgColor=light_gray) if i % 2 == 0 else None
        values = [
            pos['name'], pos['ticker'], pos['asset_type'],
            pos['quantity'], pos['avg_buy_price'],
            pos['current_price'] if pos['current_price'] else 'N/A',
            round(pos['market_value'], 2), round(pos['cost_basis'], 2),
            round(pos['pnl'], 2), round(pos['pnl_pct'], 2),
            pos['currency'], pos['broker'], pos['notes'],
        ]
        for col, val in enumerate(values, 1):
            cell = ws.cell(row=i, column=col, value=val)
            if row_fill:
                cell.fill = row_fill

        pnl_cell = ws.cell(row=i, column=9)
        if pos['pnl'] > 0:
            pnl_cell.font = Font(color='00875a', bold=True)
        elif pos['pnl'] < 0:
            pnl_cell.font = Font(color='c0392b', bold=True)

    # Summenzeile
    sum_row = len(portfolio) + 2
    ws.cell(row=sum_row, column=1, value='GESAMT').font = Font(bold=True)
    ws.cell(row=sum_row, column=7, value=round(total_value, 2)).font = Font(bold=True)
    ws.cell(row=sum_row, column=8, value=round(total_cost, 2)).font = Font(bold=True)
    pnl_cell = ws.cell(row=sum_row, column=9, value=round(total_pnl, 2))
    pnl_cell.font = Font(bold=True, color='00875a' if total_pnl >= 0 else 'c0392b')

    for col in ws.columns:
        max_len = max((len(str(c.value or '')) for c in col), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 3, 40)

    ws.freeze_panes = 'A2'

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"portfolio_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return send_file(buf, as_attachment=True, download_name=filename,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@app.route('/export/pdf')
def export_pdf():
    portfolio, total_value, total_cost = get_portfolio_data()
    total_pnl = total_value - total_cost
    total_pnl_pct = (total_pnl / total_cost * 100) if total_cost > 0 else 0.0

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            rightMargin=1.5*cm, leftMargin=1.5*cm,
                            topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []

    # Titel
    story.append(Paragraph('<b>Portfolio Report</b>', styles['Title']))
    story.append(Paragraph(
        f"Stand: {datetime.now().strftime('%d.%m.%Y %H:%M')} Uhr",
        styles['Normal']
    ))
    story.append(Spacer(1, 0.5*cm))

    # Zusammenfassung
    story.append(Paragraph('<b>Gesamtuebersicht</b>', styles['Heading2']))
    pnl_color = '#00875a' if total_pnl >= 0 else '#c0392b'
    summary_data = [
        ['Gesamtwert', f'${total_value:,.2f}'],
        ['Einstandswert', f'${total_cost:,.2f}'],
        ['Gesamtgewinn/-verlust', f'${total_pnl:,.2f}'],
        ['G&V in %', f'{total_pnl_pct:.2f}%'],
        ['Anzahl Positionen', str(len(portfolio))],
    ]
    summary_table = Table(summary_data, colWidths=[6*cm, 5*cm])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), rl_colors.HexColor('#f2f4f8')),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('PADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 0.5, rl_colors.grey),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 0.8*cm))

    # Positionstabelle
    story.append(Paragraph('<b>Positionen im Detail</b>', styles['Heading2']))
    table_data = [['Name', 'Ticker', 'Typ', 'Menge', 'Kurs', 'Marktwert', 'G&V', 'G&V %']]
    for pos in portfolio:
        table_data.append([
            pos['name'][:22],
            pos['ticker'],
            pos['asset_type'],
            f"{pos['quantity']:,.4f}",
            f"${pos['current_price']:,.2f}" if pos['current_price'] else 'N/A',
            f"${pos['market_value']:,.2f}",
            f"${pos['pnl']:,.2f}",
            f"{pos['pnl_pct']:.2f}%",
        ])

    col_w = [3.8*cm, 1.8*cm, 2*cm, 2.2*cm, 2.5*cm, 2.5*cm, 2.2*cm, 1.8*cm]
    pos_table = Table(table_data, colWidths=col_w)
    ts = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), rl_colors.HexColor('#0f3460')),
        ('TEXTCOLOR', (0, 0), (-1, 0), rl_colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('PADDING', (0, 0), (-1, -1), 4),
        ('GRID', (0, 0), (-1, -1), 0.4, rl_colors.grey),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [rl_colors.white, rl_colors.HexColor('#f8f9fa')]),
    ])
    for row_i, pos in enumerate(portfolio, 1):
        col = rl_colors.HexColor('#00875a') if pos['pnl'] >= 0 else rl_colors.HexColor('#c0392b')
        ts.add('TEXTCOLOR', (6, row_i), (7, row_i), col)
    pos_table.setStyle(ts)
    story.append(pos_table)

    doc.build(story)
    buf.seek(0)
    filename = f"portfolio_report_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
    return send_file(buf, as_attachment=True, download_name=filename,
                     mimetype='application/pdf')


# --- Demo-Daten ---
@app.route('/demo')
def add_demo_data():
    if Position.query.count() > 0:
        flash('Demo-Daten bereits vorhanden. Bitte zuerst alle Positionen loeschen.', 'info')
        return redirect(url_for('dashboard'))
    demo = [
        Position(name='Apple Inc.', ticker='AAPL', asset_type='Aktie',
                 quantity=50, avg_buy_price=150.00, currency='USD',
                 broker='Interactive Brokers', notes='Tech-Position'),
        Position(name='SAP SE', ticker='SAP.DE', asset_type='Aktie',
                 quantity=30, avg_buy_price=125.00, currency='EUR',
                 broker='Interactive Brokers'),
        Position(name='Gold (Futures)', ticker='GC=F', asset_type='Rohstoff',
                 quantity=5, avg_buy_price=1950.00, currency='USD',
                 broker='Physisch', notes='Lagerung Schweiz'),
        Position(name='Silber (Futures)', ticker='SI=F', asset_type='Rohstoff',
                 quantity=500, avg_buy_price=23.50, currency='USD',
                 broker='Physisch'),
        Position(name='Bitcoin', ticker='BTC-USD', asset_type='Krypto',
                 quantity=0.75, avg_buy_price=42000.00, currency='USD',
                 broker='Kraken'),
        Position(name='Ethereum', ticker='ETH-USD', asset_type='Krypto',
                 quantity=5, avg_buy_price=2200.00, currency='USD',
                 broker='Kraken'),
    ]
    for p in demo:
        db.session.add(p)
    db.session.commit()
    flash('Demo-Daten erfolgreich geladen!', 'success')
    return redirect(url_for('dashboard'))


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5000)
