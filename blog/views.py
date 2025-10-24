from django.db.models import Count, Q
from django.core.paginator import Paginator
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
import math

from .models import Post, Category, Comment
from .forms import SignUpForm, PostForm, CommentForm


# ---------- Utils ----------
def estimate_reading_time(text: str) -> int:
    """Rough reading time in minutes (min 1). Assumes ~200 wpm."""
    if not text:
        return 1
    words = len(text.split())
    return max(1, math.ceil(words / 200))


# ---------- Public browsing ----------
def post_list(request, slug=None):
    categories = Category.objects.order_by("name")
    posts_qs = (
        Post.objects
        .select_related("author", "category")
        .annotate(likes_count=Count("likes"), comments_count=Count("comments"))
        .order_by("-created_at")
    )

    active_category = None
    if slug:
        active_category = get_object_or_404(Category, slug=slug)
        posts_qs = posts_qs.filter(category=active_category)

    q = request.GET.get("q", "").strip()
    if q:
        posts_qs = posts_qs.filter(
            Q(title__icontains=q) |
            Q(excerpt__icontains=q) |
            Q(content__icontains=q)
        )

    paginator = Paginator(posts_qs, 6)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    for p in page_obj.object_list:
        combined = f"{p.excerpt or ''} {p.content or ''}".strip()
        p.reading_time = estimate_reading_time(combined)

    ctx = {
        "categories": categories,
        "active_category": active_category,
        "q": q,
        "page_obj": page_obj,
    }
    return render(request, "blog/post_list.html", ctx)


def post_detail(request, slug):
    post = get_object_or_404(
        Post.objects.select_related("author", "category")
        .annotate(likes_count=Count("likes"), comments_count=Count("comments")),
        slug=slug
    )
    related = (
        Post.objects.filter(category=post.category)
        .exclude(pk=post.pk)
        .order_by("-created_at")[:3]
        .annotate(likes_count=Count("likes"))
    )

    user_liked = False
    if request.user.is_authenticated:
        user_liked = post.likes.filter(user=request.user).exists()

    reading_time = estimate_reading_time(f"{post.excerpt or ''} {post.content or ''}")

    form = CommentForm()
    return render(
        request,
        "blog/post_detail.html",
        {
            "post": post,
            "related": related,
            "form": form,
            "user_liked": user_liked,
            "reading_time": reading_time,
        },
    )


def explore(request):
    # Featured (top liked)
    featured = (
        Post.objects.select_related("author", "category")
        .annotate(likes_count=Count("likes"), comments_count=Count("comments"))
        .order_by("-likes_count", "-created_at")[:3]
    )
    for p in featured:
        p.reading_time = estimate_reading_time(f"{p.excerpt or ''} {p.content or ''}")

    # Categories with counts
    categories = Category.objects.annotate(post_count=Count("posts")).order_by("name")

    # Recent posts
    recent = (
        Post.objects.select_related("author", "category")
        .annotate(likes_count=Count("likes"), comments_count=Count("comments"))
        .order_by("-created_at")[:6]
    )
    for p in recent:
        p.reading_time = estimate_reading_time(f"{p.excerpt or ''} {p.content or ''}")

    # Popular authors (by # of posts)
    top_authors = (
        Post.objects.values("author__username")
        .annotate(total=Count("id"))
        .order_by("-total")[:3]
    )

    return render(
        request,
        "blog/explore.html",
        {
            "featured": featured,
            "categories": categories,
            "recent": recent,
            "top_authors": top_authors,
        },
    )


def about(request):
    return render(request, "blog/about.html")


# ---------- Auth ----------
def signup(request):
    if request.user.is_authenticated:
        messages.info(request, "You are already logged in.")
        return redirect("home")

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome to ByteBlog! Your account is ready.")
            return redirect("home")
    else:
        form = SignUpForm()

    return render(request, "registration/signup.html", {"form": form})


# ---------- Posts CRUD ----------
def _ensure_owner(request, post):
    return request.user.is_authenticated and (request.user == post.author or request.user.is_superuser)


@login_required
def post_create(request):
    if request.method == "POST":
        form = PostForm(request.POST)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            if not post.excerpt and post.content:
                post.excerpt = (post.content.strip().replace("\n", " "))[:180]
            post.save()
            messages.success(request, "Post published.")
            return redirect(post.get_absolute_url())
    else:
        form = PostForm()
    return render(request, "blog/post_form.html", {"form": form, "mode": "create"})


@login_required
def post_edit(request, slug):
    post = get_object_or_404(Post, slug=slug)
    if not _ensure_owner(request, post):
        messages.error(request, "You don't have permission to edit this post.")
        return redirect(post.get_absolute_url())

    if request.method == "POST":
        form = PostForm(request.POST, instance=post)
        if form.is_valid():
            post = form.save()
            if not post.excerpt and post.content:
                post.excerpt = (post.content.strip().replace("\n", " "))[:180]
                post.save(update_fields=["excerpt"])
            messages.success(request, "Post updated.")
            return redirect(post.get_absolute_url())
    else:
        form = PostForm(instance=post)
    return render(request, "blog/post_form.html", {"form": form, "mode": "edit", "post": post})


@login_required
def post_delete(request, slug):
    post = get_object_or_404(Post, slug=slug)
    if not _ensure_owner(request, post):
        messages.error(request, "You don't have permission to delete this post.")
        return redirect(post.get_absolute_url())

    if request.method == "POST":
        post.delete()
        messages.success(request, "Post deleted.")
        return redirect("home")

    return render(request, "blog/confirm_delete.html", {"post": post})


# ---------- Likes (AJAX) ----------
@login_required
@require_POST
def toggle_like(request):
    post_id = request.POST.get("post_id")
    try:
        post = Post.objects.get(id=post_id)
    except Post.DoesNotExist:
        return JsonResponse({"error": "Post not found"}, status=404)

    like, created = post.likes.get_or_create(user=request.user)
    if not created:
        like.delete()
        liked = False
    else:
        liked = True

    count = post.likes.count()
    return JsonResponse({"liked": liked, "count": count})


# ---------- Comments ----------
@login_required
@require_POST
def add_comment(request, slug):
    post = get_object_or_404(Post, slug=slug)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.user = request.user
        comment.save()
        messages.success(request, "Comment added.")
    else:
        messages.error(request, "Please write something before posting your comment.")
    return redirect(post.get_absolute_url() + "#comments")


@login_required
def comment_edit(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    if request.user != comment.user and not request.user.is_superuser:
        messages.error(request, "You don't have permission to edit this comment.")
        return redirect(comment.post.get_absolute_url() + "#comments")

    if request.method == "POST":
        form = CommentForm(request.POST, instance=comment)
        if form.is_valid():
            form.save()
            messages.success(request, "Comment updated.")
            return redirect(comment.post.get_absolute_url() + "#comments")
    else:
        form = CommentForm(instance=comment)

    return render(request, "blog/comment_form.html", {"form": form, "comment": comment})


@login_required
def comment_delete(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    if request.user != comment.user and not request.user.is_superuser:
        messages.error(request, "You don't have permission to delete this comment.")
        return redirect(comment.post.get_absolute_url() + "#comments")

    if request.method == "POST":
        post_url = comment.post.get_absolute_url() + "#comments"
        comment.delete()
        messages.success(request, "Comment deleted.")
        return redirect(post_url)

    return render(request, "blog/confirm_comment_delete.html", {"comment": comment})
