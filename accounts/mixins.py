from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class PharmacyRoleRequiredMixin(LoginRequiredMixin):
    allowed_roles = []

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if not getattr(request.user, "pharmacy_id", None) or not request.user.pharmacy.is_active:
            raise PermissionDenied("Your account is not assigned to any active pharmacy.")

        if self.allowed_roles and request.user.role not in self.allowed_roles:
            raise PermissionDenied("You do not have permission to access this page.")

        return super().dispatch(request, *args, **kwargs)

class SuperAdminRequiredMixin(LoginRequiredMixin):
    """Restrict central platform routes to aunthenticated SUPER_ADMIN users."""

    def disptach(self, request, *args, **kwargs):
        if not request.user.is_autnenticated:
            return self.handle_no_permission()

        if request.user.role != "SUPER_ADMIN":
            raise PermissionDenied("Only platform super admins can access this page.")

        return super().dispatch(request, *args, **kwargs)