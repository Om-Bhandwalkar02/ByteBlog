from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    # Home / listing
    path("", views.post_list, name="home"),

    # Explore & About
    path("explore/", views.explore, name="explore"),
    path("about/", views.about, name="about"),

    # CRUD (posts) — keep before slug route
    path("post/create/", views.post_create, name="post_create"),
    path("post/<slug:slug>/edit/", views.post_edit, name="post_edit"),
    path("post/<slug:slug>/delete/", views.post_delete, name="post_delete"),

    # Likes (AJAX)
    path("toggle-like/", views.toggle_like, name="toggle_like"),

    # Comments
    path("post/<slug:slug>/comment/", views.add_comment, name="add_comment"),
    path("comment/<int:pk>/edit/", views.comment_edit, name="comment_edit"),
    path("comment/<int:pk>/delete/", views.comment_delete, name="comment_delete"),

    # Post detail
    path("post/<slug:slug>/", views.post_detail, name="post_detail"),

    # Category filter
    path("category/<slug:slug>/", views.post_list, name="post_by_category"),

    # Auth
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("signup/", views.signup, name="signup"),
]
