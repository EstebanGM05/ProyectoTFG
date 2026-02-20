from flask import render_template, request, redirect, url_for, session, flash
from model import app, db, User, Character, Favorite, Friend, sync_api_to_db
from riot_api import get_most_played_role

@app.route('/')
def index():
    role_filter = request.args.get('role')
    search_query = request.args.get('search')
    
    query = Character.query
    if role_filter:
        query = query.filter(Character.role.contains(role_filter.capitalize()))
    if search_query:
        query = query.filter(Character.name.contains(search_query))
    
    champions = query.all()
    return render_template('index.html', champions=champions)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username'], 
                                   password=request.form['password']).first()
        if user:
            session['user_id'] = user.id
            session['username'] = user.username
            return redirect(url_for('index'))
        flash("Credenciales incorrectas")
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        try:
            u = User(username=request.form['username'], password=request.form['password'])
            db.session.add(u)
            db.session.commit()
            return redirect(url_for('login'))
        except:
            return "Error: El usuario ya existe."
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/add_favorite/<int:champ_id>')
def add_favorite(champ_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    exists = Favorite.query.filter_by(user_id=session['user_id'], champ_id=str(champ_id)).first()
    if not exists:
        f = Favorite(champ_id=str(champ_id), user_id=session['user_id'])
        db.session.add(f)
        db.session.commit()
    return redirect(url_for('index'))

@app.route('/favorites')
def show_favorites():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    fave_objs = Favorite.query.filter_by(user_id=session['user_id']).all()
    fave_ids = [int(f.champ_id) for f in fave_objs]
    champions = Character.query.filter(Character.id.in_(fave_ids)).all()
    
    return render_template('index.html', champions=champions, is_favorites_page=True)

@app.route('/update-db/<lang>')
def update_db(lang):
    sync_api_to_db(lang)
    flash(f"Base de datos actualizada en idioma: {lang}")
    return redirect(url_for('index'))

@app.route('/match-history', methods=['GET', 'POST'])
def match_history():
    matches_data = []
    error = None
    player_data = {}
    winrates = {}
    
    if request.method == 'POST' or request.args.get('game_name'):
        game_name = request.form.get('game_name') or request.args.get('game_name')
        tag_line = request.form.get('tag_line') or request.args.get('tag_line')
        
        if game_name and tag_line:
            from riot_api import get_puuid, get_matches, get_match_details, get_participant_data
            
            puuid = get_puuid(game_name, tag_line)
            
            if puuid:
                match_ids = get_matches(puuid, count=30)
                
                for mid in match_ids:
                    details = get_match_details(mid)
                    if details:
                        p_data = get_participant_data(details, puuid)
                        if p_data:
                            matches_data.append(p_data)
                
                # Sort by timestamp descending (most recent first)
                matches_data.sort(key=lambda m: m.get('game_timestamp', 0), reverse=True)
                
                # Compute per-day winrates
                from collections import defaultdict
                day_stats = defaultdict(lambda: {'wins': 0, 'total': 0})
                for m in matches_data:
                    d = m['game_date']
                    day_stats[d]['total'] += 1
                    if m['win']:
                        day_stats[d]['wins'] += 1
                winrates = {
                    d: {
                        'wins': s['wins'],
                        'total': s['total'],
                        'pct': round(s['wins'] / s['total'] * 100)
                    }
                    for d, s in day_stats.items()
                }
                
                player_data = {'game_name': game_name, 'tag_line': tag_line}
            else:
                error = "No se encontró el usuario. Verifica el Riot ID y el Tag."
        else:
            error = "Por favor ingresa tanto el Nombre como el Tag."
            
    return render_template('match_history.html', matches=matches_data, error=error, player=player_data, winrates=winrates)

@app.route('/friends', methods=['GET', 'POST'])
def friends():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    if request.method == 'POST':
        name = request.form.get('name')
        tag = request.form.get('tag')
        
        if name and tag:
            # Check if friend already exists for this user
            existing = Friend.query.filter_by(user_id=session['user_id'], name=name, tag=tag).first()
            if existing:
                flash("Este amigo ya está en tu lista.")
            else:
                data = get_most_played_role(name, tag)
                if data:
                    role = data.get('role', 'UNKNOWN')
                    if role:
                        role = role.upper().strip()
                        
                    last_champ = data.get('last_champion', 'Unknown')
                    
                    new_friend = Friend(
                        user_id=session['user_id'], 
                        name=name, 
                        tag=tag, 
                        role=role,
                        last_champion=last_champ
                    )
                    db.session.add(new_friend)
                    db.session.commit()
                    flash(f"Amigo {name}#{tag} añadido. Main: {role}, Último: {last_champ}")
                else:
                    flash("No se pudo encontrar el usuario o sus partidas.")
        else:
            flash("Por favor ingresa nombre y tag.")
            
    friends_list = Friend.query.filter_by(user_id=session['user_id']).all()
    return render_template('friends.html', friends=friends_list)

@app.route('/delete_friend/<int:friend_id>')
def delete_friend(friend_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    friend = Friend.query.get(friend_id)
    if friend and friend.user_id == session['user_id']:
        db.session.delete(friend)
        db.session.commit()
        flash("Amigo eliminado.")
        
    return redirect(url_for('friends'))

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_info':
            user.username = request.form.get('username')
            user.riot_name = request.form.get('riot_name')
            user.riot_tag = request.form.get('riot_tag')
            user.email = request.form.get('email')
            db.session.commit()
            flash("Información actualizada correctamente.")
            
        elif action == 'change_password':
            current_pw = request.form.get('current_password')
            new_pw = request.form.get('new_password')
            if user.password == current_pw:
                user.password = new_pw
                db.session.commit()
                flash("Contraseña cambiada exitosamente.")
            else:
                flash("La contraseña actual es incorrecta.")

        elif action == 'set_profile_champion':
            champ_image = request.form.get('champ_image')
            if champ_image:
                user.profile_picture = champ_image
                db.session.commit()
                flash("Foto de perfil actualizada.")
                
    champions = Character.query.order_by(Character.name).all()
    
    fave_objs = Favorite.query.filter_by(user_id=user.id).all()
    fave_ids = [int(f.champ_id) for f in fave_objs]
    fave_champions = Character.query.filter(Character.id.in_(fave_ids)).order_by(Character.name).all()
    
    return render_template('profile.html', user=user, champions=champions, fave_champions=fave_champions)

@app.route('/delete_account', methods=['POST'])
def delete_account():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    user = User.query.get(session['user_id'])
    
    # Delete related data first (optional if cascade is set, but safer here)
    Favorite.query.filter_by(user_id=user.id).delete()
    Friend.query.filter_by(user_id=user.id).delete()
    
    db.session.delete(user)
    db.session.commit()
    session.clear()
    flash("Tu cuenta ha sido eliminada permanentemente.")
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)