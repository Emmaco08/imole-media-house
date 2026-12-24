from flask import Blueprint, render_template, redirect, url_for, flash
from flask_login import login_required, current_user
from app.models.article import Article
from app.models.bookmark import Bookmark
from app.models.like import ArticleLike
from app.models.comment import Comment

account_bp = Blueprint('account', __name__)

@account_bp.route('/my-account')
@login_required
def dashboard():
    from sqlalchemy.orm import joinedload
    from app.extensions import db

    def collection(model):
        return (db.session.query(Article)
                .join(model, model.article_id == Article.id)
                .filter(model.user_id == current_user.id, Article.status == 'published')
                .options(joinedload(Article.category))
                .order_by(model.created_at.desc(), model.id.desc()).all())

    comments = (Comment.query.join(Comment.article)
                .filter(Comment.user_id == current_user.id, Article.status == 'published')
                .options(joinedload(Comment.article).joinedload(Article.category))
                .order_by(Comment.created_at.desc()).limit(20).all())
    return render_template('account/dashboard.html', no_ads=True,
                           saved_articles=collection(Bookmark), liked_articles=collection(ArticleLike),
                           comments=comments)


@account_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    return edit_profile('account/profile.html', 'account.profile')


def edit_profile(template, endpoint):
    from flask import request
    from app.extensions import db
    from app.utils.r2_helper import upload_to_r2

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        photo = request.files.get('avatar')
        if not 2 <= len(name) <= 120:
            flash('Use a display name between 2 and 120 characters.', 'error')
            return redirect(url_for(endpoint))
        if photo and photo.filename:
            try:
                current_user.avatar = upload_to_r2(photo, folder='avatars', max_width=480, watermark=False)['url']
            except Exception:
                flash('Photo upload failed. Choose a JPG, PNG or WebP image under 5 MB.', 'error')
                return redirect(url_for(endpoint))
        elif request.form.get('remove'):
            current_user.avatar = None
        current_user.name = name
        current_user.bio = request.form.get('bio', '').strip()[:500] or None
        db.session.commit()
        flash('Your profile has been updated.', 'success')
        return redirect(url_for(endpoint))
    return render_template(template)
