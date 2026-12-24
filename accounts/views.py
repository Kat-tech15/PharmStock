from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import IntegrityError, transaction
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views import View
from .mixins import PharmacyRoleRequiredMixin, SuperAdminRequiredMixin
from .models import User, Pharmacy

ASSIGNABLE_ROLES = [
    ('PHARMACIST', 'Pharmacist')
]

class HomeRedirectView(LoginRequiredMixin, View):
    """Route authenticated users to their role's landing page."""
    def get(self, request):
        if request.user.role == "SUPER_ADMIN":
            return redirect('pharmacy_onboarding')

        if getattr(request.user, "pharmacy_id", None) and request.user.pharmacy.is_active:
            return redirect('stock_list')

        raise PermissionDenied("Your account is not assigned to an active pharmacy.")
from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from .models import User


class PharmacyLoginView(View):
    """Sign in active users"""

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("home")
        return render(request, "accounts/login.html")

    def post(self, request):
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")

        user = User.objects.filter(username__iexact=username).first()
        if user is None or not user.check_password(password):
            messages.error(request, "Invalid username or password. Please try again.")
            return render(request, "accounts/login.html", {"username": username})

        if not user.is_active:
            messages.warning(
                request,
                "Your account has been deactivated. Please contact the pharmacy owner to have it activated.",
            )
            return render(request, "accounts/login.html", {"username": username})

        login(request, user)
        next_url = request.POST.get("next") or request.GET.get("next")
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("home")


class StaffListView(PharmacyRoleRequiredMixin, View):
    """List staff in owner's pharmacy and create new Pharmacist accounts."""
    allowed_roles = ['OWNER']
    
    def get(self, request):
        staff_members = User.objects.filter(
            pharmacy=request.user.pharmacy
        ).exclude(id=request.user.id).order_by('role', 'username')

        return render(request, 'accounts/staff_list.html', {
            'staff_members': staff_members,
            'role_choices': ASSIGNABLE_ROLES,
        })

    @transaction.atomic
    def post(self, request):
        username = request.POST.get('username', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        role = request.POST.get('role', 'PHARMACIST').strip()
        password = request.POST.get('password', '')

        valid_roles = {value for value, _ in ASSIGNABLE_ROLES}
        if role not in valid_roles:
            messages.error(request, "Owners can only assing Pharmacist roles.")
            return redirect('staff_list')
        
        if not username or not password:
            messages.error(request, "Username and password are required.")
         
        candidate = User(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email,
            role=role,
            pharmacy=request.user.pharmacy,
        )

        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect('staff_list')

        try:
            User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                role=role,
                pharmacy=request.user.pharmacy,
                is_staff=False,
                is_superuser=False,
            )
        except IntegrityError:
            messages.error(request, f"Username '{username}' is already taken.")
            return redirect('staff_list')

        messages.success(request, f"Added {username} as {dict(ASSIGNABLE_ROLES)[role]}.")
        return redirect('staff_list')

class ToggleStaffStatusView(PharmacyRoleRequiredMixin, View):
    """Activate or deactivate a staff account inside owner's pharmacy."""
    allowed_roles = ['OWNER']

    @transaction.atomic
    def post(self, request, user_id):
        member = get_object_or_404(
            User,
            id=user_id,
            pharmacy=request.user.pharmacy,
            role__in=[value for value, _ in ASSIGNABLE_ROLES],
        )
        member.is_active = not member.is_active
        member.save(update_fields=["is_active"])

        state = "activated" if member.is_active else "deactivated"
        messages.success(request, f"Account '{member.username}' {state}.")
        return redirect('staff_list')
        
class ResetStaffPasswordView(PharmacyRoleRequiredMixin, View):
    """Allow a pharmacy owner to reset a Pharmacist password."""
    allowed_roles = ["OWNER"]

    @transaction.atomic
    def post(self, request, user_id):
        member = get_object_or_404(
            User,
            id=user_id,
            pharmacy=request.user.pharmacy,
            role__in=[value for value, _ in ASSIGNABLE_ROLES],
        )

        new_password = request.POST.get("new_password", "")
        if not new_password:
            messages.error(request, "Enter a new password before resetting.")
            return redirect('staff_list')

        try:
            validate_password(new_password, user=member)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect('staff_list')

        member.set_password(new_password)
        member.save(update_fields=['password'])

        messages.success(request, f"Password updated for '{member.username}'.")
        return redirect('staff_list')

class PharmacyOnboardingView(SuperAdminRequiredMixin, View):
    """List all registered pharmacies and onboard a new pharmacy with its first Owner."""

    def get(self, request):
        pharmacies = Pharmacy.objects.prefetch_related("staff").order_by("-created_at")
        rows = []
        for pharmacy in pharmacies:
            owners = [u for u in pharmacy.staff.all() if u.role == 'OWNER']
            rows.append({
                "pharmacy": pharmacy,
                "owners": owners,
                "staff_count": len(pharmacy.staff.all()),
            })

        return render(request, 'accounts/pharmacy_onboarding.html', {
            "pharmacy_rows": rows,
        })

    @transaction.atomic
    def post(self, request):
        pharmacy_name = request.POST.get('pharmacy_name', '').strip()
        location = request.POST.get('location', '').strip()
        phone = request.POST.get('phone', '').strip()

        owner_username = request.POST.get('owner_username', '').strip()
        owner_first_name = request.POST.get('owner_first_name', '').strip()
        owner_last_name = request.POST.get('owner_last_name', '').strip()
        owner_email = request.POST.get('owner_email', '').strip()
        owner_password = request.POST.get('owner_password', '')

        if not pharmacy_name or not owner_username or not owner_password:
            messages.error(request, "Pharmacy name, owner username, and initial password are required.")
            return redirect('pharmacy_onboarding')

        pharmacy = Pharmacy.objects.create(
            name=pharmacy_name,
            location=location,
            phone=phone,
            is_active=True
        )

        candidate = User(
            username=owner_username,
            first_name=owner_first_name,
            last_name=owner_last_name,
            email=owner_email,
            role='OWNER',
            pharmacy=pharmacy,
        )
        try:
            validate_password(owner_password, user=candidate)
        except ValidationError as exc:
            transaction.set_rollback(True)
            messages.error(request, " ".join(exc.messages))
            return redirect('pharmacy_onboarding')

        try:
            User.objects.create_user(
                username=owner_username,
                email=owner_email,
                password=owner_password,
                first_name=owner_first_name,
                last_name=owner_last_name,
                role='OWNER',
                pharmacy=pharmacy,
                is_staff=False,
                is_superuser=False,
            )
        except IntegrityError:
            transaction.set_rollback(True)
            messages.error(request, f"Username '{owner_username}' is already taken.")
            return redirect('pharmacy_onboarding')

        messages.success(
            request,
            f"Onboarded '{pharmacy_name}' with owner '{owner_username}'.",
        )
        return redirect("pharmacy_onboarding")

class TogglePharmacyStatusView(SuperAdminRequiredMixin, View):
    """Enable or suspenf a pharmacy across all of its assigned accounts."""

    @transaction.atomic
    def post(self, request, pharmacy_id):
        pharmacy = get_object_or_404(Pharmacy, id=pharmacy_id)
        pharmacy.is_active = not pharmacy.is_active
        pharmacy.save(update_fields=["is_active"])

        state = "activated" if pharmacy.is_active else "suspended"
        messages.success(request, f"Pharmacy '{pharmacy.name}' {state}.")
        return redirect("pharmacy_onboarding")

class DeletePharmacistView(LoginRequiredMixin, View):
    """Allows thr Owner to delete a user in thier premisis."""
    allowed_roles = ['OWNER']

    def post(self, request, user_id):
        pharmacist = get_object_or_404(
            User, id=user_id, pharmacy=request.user.pharmacy,
            role='PHARMACIST',
        )
        pharmacist.is_active = False
        pharmacist.pharmacy = None
        pharmacist.save(update_fields=['is_active', 'pharmacy'])
        messages.success(request, f"Removed {pharmacist.username} from your pharmacy staff.")
        return redirect('staff_list')