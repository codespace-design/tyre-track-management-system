# core/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Sum, Count, F
from django.urls import reverse
from django.db import transaction
from django.forms import modelform_factory
from django.http import JsonResponse, HttpResponseBadRequest
from django.http import JsonResponse, HttpResponse
from django.shortcuts import Http404
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from io import BytesIO
from reportlab.lib.units import cm


from .models import (
    GSTSetting, TyreSize, Bill, BillItem, Customer, Vehicle,
    BillingStaffProfile, InventoryItem, Supplier,
    InventoryUsage, InventoryAlert
)
from .forms import (
    StaffSignupForm, BillForm, BillItemFormSet, CustomerForm,
    InventoryUsageFormSet, SupplierForm, InventoryItemForm
)
from django.db.models.functions import TruncMonth, TruncWeek

# helpers
def is_admin(user):
    return user.is_superuser

def is_billing_staff(user):
    try:
        profile = user.billingstaffprofile
        return profile.approved
    except BillingStaffProfile.DoesNotExist:
        return False

# -----------------------
# Auth / Signup / Logout
# -----------------------
def login_view(request):
    signup_banner = False
    if request.session.pop('signup_success', False):
        signup_banner = True
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user:
            # Enforce billing staff approval before allowing login
            if not user.is_superuser:
                try:
                    profile = user.billingstaffprofile
                    if not profile.approved:
                        return render(request, 'core/login.html', {'error': 'Your account is pending approval by admin.', 'signup_banner': signup_banner})
                except BillingStaffProfile.DoesNotExist:
                    return render(request, 'core/login.html', {'error': 'Your account is not registered as billing staff.', 'signup_banner': signup_banner})
            login(request, user)
            return redirect('core:dashboard')
        else:
            return render(request, 'core/login.html', {'error': 'Invalid credentials', 'signup_banner': signup_banner})
    return render(request, 'core/login.html', {'signup_banner': signup_banner})

def logout_view(request):
    logout(request)
    return redirect('core:login')

def staff_signup(request):
    if request.method == 'POST':
        form = StaffSignupForm(request.POST)
        if form.is_valid():
            user = form.save(commit=True)  # UserCreationForm handles password hashing
            # ensure profile exists & is pending approval already done in form.save()
            request.session['signup_success'] = True
            messages.success(request, "Account requested — awaiting admin approval.")
            return redirect('core:login')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = StaffSignupForm()

    return render(request, 'core/staff_signup.html', {'form': form})


# -----------------------
# Dashboard
# -----------------------
@login_required
@login_required
def dashboard(request):
    # Allow lightweight AJAX post to clear session key after auto-download
    if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        if request.POST.get('action') == 'clear_last_bill':
            try:
                if 'last_bill_id' in request.session:
                    del request.session['last_bill_id']
            except Exception:
                pass
            return JsonResponse({'ok': True})
    """
    Admin dashboard — KPIs + separate charts.
    Uses DB-side TruncMonth/TruncWeek when possible; falls back to Python grouping
    if the database returns datetime values Django cannot parse (common with some MySQL setups).
    """
    if request.user.is_superuser:
        bills = Bill.objects.all().order_by('created_at')

        total_revenue = bills.aggregate(total=Sum('total'))['total'] or 0
        total_bills = bills.count()
        total_customers = Customer.objects.count()
        total_suppliers = Supplier.objects.count()

        # Try DB-side truncation first (fast). If it raises ValueError (DB timezone issues),
        # fall back to Python grouping.
        months = []
        month_sums = []
        weeks = []
        week_sums = []
        try:
            monthly_qs = bills.annotate(month=TruncMonth('created_at')) \
                              .values('month') \
                              .annotate(sum=Sum('total')) \
                              .order_by('month')
            months = [m['month'].strftime('%Y-%m') for m in monthly_qs]
            month_sums = [float(m['sum'] or 0) for m in monthly_qs]

            weekly_qs = bills.annotate(week=TruncWeek('created_at')) \
                             .values('week') \
                             .annotate(sum=Sum('total')) \
                             .order_by('week')
            weeks = [w['week'].strftime('%Y-%U') for w in weekly_qs]
            week_sums = [float(w['sum'] or 0) for w in weekly_qs]

        except ValueError:
            # Fallback: group in Python by month and by ISO week.
            # This is slightly slower (Python-level) but avoids DB tz problems.
            from collections import OrderedDict
            month_map = OrderedDict()
            week_map = OrderedDict()
            for b in bills:
                if not b.created_at:
                    continue
                # ensure created_at is a datetime object
                dt = b.created_at
                # month key like '2025-10'
                mk = f"{dt.year:04d}-{dt.month:02d}"
                month_map.setdefault(mk, 0.0)
                month_map[mk] += float(b.total or 0)

                # week key using ISO week number (year-week)
                # use isocalendar() -> (iso_year, iso_week, iso_weekday)
                iso = dt.isocalendar()
                wk = f"{iso[0]:04d}-{iso[1]:02d}"
                week_map.setdefault(wk, 0.0)
                week_map[wk] += float(b.total or 0)

            months = list(month_map.keys())
            month_sums = [month_map[k] for k in months]
            weeks = list(week_map.keys())
            week_sums = [week_map[k] for k in weeks]

        # Top tyre sizes by revenue (DB-side is fine)
        tops = BillItem.objects.values(size_name=F('tyre_size__name')) \
                .annotate(revenue=Sum(F('price') * F('quantity'))) \
                .order_by('-revenue')[:6]
        top_sizes = [t['size_name'] for t in tops]
        top_revenues = [float(t['revenue'] or 0) for t in tops]

        processed_count = BillItem.objects.filter(processed=True).count()
        unprocessed_count = BillItem.objects.filter(processed=False).count()

        context = {
            'total_revenue': total_revenue,
            'total_bills': total_bills,
            'total_customers': total_customers,
            'total_suppliers': total_suppliers,
            'months': months, 'month_sums': month_sums,
            'weeks': weeks, 'week_sums': week_sums,
            'top_sizes': top_sizes, 'top_revenues': top_revenues,
            'processed_count': processed_count, 'unprocessed_count': unprocessed_count,
        }
        return render(request, 'core/dashboard.html', context)

    else:
        # Billing staff — simplified personal dashboard
        bills = Bill.objects.filter(created_by=request.user)
        total = bills.aggregate(total=Sum('total'))['total'] or 0
        open_items = BillItem.objects.filter(bill__created_by=request.user, processed=False).count()
        return render(request, 'core/dashboard.html', {'staff': True, 'bills': bills, 'total': total, 'open_items': open_items})


# -----------------------
# Admin: Approve staff
# -----------------------
@login_required
@user_passes_test(is_admin)
def staff_pending_list(request):
    pending = BillingStaffProfile.objects.filter(approved=False)
    if request.method == 'POST':
        # Normalize action signal from submit
        action = (request.POST.get('action') or '').strip().lower()
        if not action:
            # Fallback if some browsers omit the value
            if 'approve' in request.POST:
                action = 'approve'
            elif 'reject' in request.POST:
                action = 'reject'
        profile_id = request.POST.get('profile_id')
        try:
            profile = get_object_or_404(BillingStaffProfile, id=profile_id)
            if action == 'approve':
                profile.approved = True
                profile.save()
                messages.success(request, f"Approved {profile.user.username}")
            elif action == 'reject':
                uname = profile.user.username
                profile.user.delete()
                messages.info(request, f"Rejected and removed {uname}")
            else:
                messages.error(request, 'Invalid action. Please use Approve or Reject.')
        except Exception as e:
            messages.error(request, f"Operation failed: {e}")
        return redirect('core:staff_pending')
    return render(request, 'core/staff_pending_list.html', {'pending': pending})

@login_required
@user_passes_test(is_admin)
def staff_list(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        profile_id = request.POST.get('profile_id')
        profile = get_object_or_404(BillingStaffProfile, id=profile_id)
        if action == 'approve':
            profile.approved = True
            profile.save()
            messages.success(request, f"Approved {profile.user.username}")
        elif action == 'delete':
            uname = profile.user.username
            profile.user.delete()
            messages.info(request, f"Deleted {uname}")
        return redirect('core:staff_list')
    staff = BillingStaffProfile.objects.select_related('user').all().order_by('-created_at')
    return render(request, 'core/staff_list.html', {'staff': staff})

# --------------------------------------
# Billing: tyres + consumables + inventory
# --------------------------------------
# --- API: get tyre size base price (AJAX)
@login_required
def tyresize_price_api(request, pk):
    try:
        ts = TyreSize.objects.get(pk=pk)
    except TyreSize.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    return JsonResponse({'base_price': float(ts.base_price)})


# --- billing_create: ensure usages saved & inventory deducted (replace your existing billing_create)
@login_required
@user_passes_test(is_billing_staff)
def billing_create(request):
    """
    Create Bill with tyre items + consumables usage.
    - JS will pre-fill unit price and per-line totals on the client.
    - Server enforces tyresize base price default and inventory deductions.
    """
    VehicleForm = modelform_factory(Vehicle, fields=['registration_number', 'model', 'tyre_size', 'notes'])
    customer_form = CustomerForm(request.POST or None, prefix='cust')
    vehicle_form = VehicleForm(request.POST or None, prefix='veh')

    if request.method == 'POST':
        form = BillForm(request.POST)
        billitem_formset = BillItemFormSet(request.POST, prefix='items')
        usage_formset = InventoryUsageFormSet(request.POST, prefix='usage')

        # Create inline customer if provided and bill has no customer
        if not form.data.get('customer') and customer_form.is_valid() and customer_form.cleaned_data.get('name'):
            # we'll create after validation

            pass

        if not (form.is_valid() and billitem_formset.is_valid() and usage_formset.is_valid()):
            messages.error(request, "Please correct errors in the form(s) before submitting.")
        else:
            # validate usage quantities
            usage_errors = []
            for uform in usage_formset:
                if uform.cleaned_data and not uform.cleaned_data.get('DELETE', False):
                    inv_item = uform.cleaned_data.get('inventory_item')
                    qty_used = uform.cleaned_data.get('quantity_used') or 0
                    if inv_item and qty_used > inv_item.quantity:
                        usage_errors.append(f"{inv_item.name}: requested {qty_used} but only {inv_item.quantity} available")

            if usage_errors:
                for e in usage_errors:
                    messages.error(request, e)
            else:
                try:
                    with transaction.atomic():
                        # Save bill header
                        bill = form.save(commit=False)

                        # inline customer creation
                        if not bill.customer and customer_form.is_valid() and customer_form.cleaned_data.get('name'):
                            bill.customer = customer_form.save()

                        bill.created_by = request.user
                        bill.save()

                        # inline vehicle creation & attach
                        if vehicle_form.is_valid() and vehicle_form.cleaned_data.get('registration_number'):
                            v = vehicle_form.save(commit=False)
                            v.customer = bill.customer
                            v.save()
                            if not bill.vehicle:
                                bill.vehicle = v
                                bill.save()

                        # BILL ITEMS: set default price from tyre size if price blank or zero
                        billitem_formset.instance = bill
                        bill_items = billitem_formset.save(commit=False)
                        for bi in bill_items:
                            if not bi.price or float(bi.price) == 0:
                                if bi.tyre_size:
                                    bi.price = bi.tyre_size.base_price
                            bi.save()
                        # handle deleted items
                        for obj in billitem_formset.deleted_objects:
                            obj.delete()

                        # USAGE FORMSET: save usages and deduct inventory
                        usage_formset.instance = bill
                        usages = usage_formset.save(commit=False)
                        total_consumables_cost = 0.0
                        for usage in usages:
                            inv = usage.inventory_item
                            # server-side guard: cannot consume when stock is zero
                            if inv.quantity <= 0 and int(usage.quantity_used or 0) > 0:
                                raise ValueError(f"{inv.name} is out of stock")
                            if int(usage.quantity_used or 0) > inv.quantity:
                                raise ValueError(f"{inv.name}: requested {usage.quantity_used} but only {inv.quantity} available")
                            usage.unit_cost = inv.unit_cost  # enforce admin-set price
                            usage.save()
                            # deduct inventory
                            inv.quantity = max(inv.quantity - int(usage.quantity_used), 0)
                            inv.save()
                            total_consumables_cost += float(usage.line_cost())
                            # create low-stock alert when necessary
                            if inv.is_low_stock():
                                if not InventoryAlert.objects.filter(inventory_item=inv, acknowledged=False).exists():
                                    InventoryAlert.objects.create(inventory_item=inv, quantity=inv.quantity)

                        # handle deletes (if any) - for new bill none expected
                        for obj in usage_formset.deleted_objects:
                            # if editing existing bill later, you'd restore inventory here
                            pass

                        # compute totals and gst
                        gst_obj = GSTSetting.objects.last()
                        gst_percent = float(gst_obj.gst_percent) if gst_obj else 18.0

                        tyres_subtotal = sum([float(item.line_total()) for item in bill.items.all()])
                        subtotal = tyres_subtotal + total_consumables_cost
                        gst_amount = subtotal * gst_percent / 100.0

                        bill.subtotal = subtotal
                        bill.gst_amount = gst_amount
                        bill.total = subtotal + gst_amount
                        bill.save()

                    # Notify and redirect to dashboard with download link stored in session
                    messages.success(request, f"Bill #{bill.id} created — ₹{bill.total:.2f}.")
                    return redirect(f"{reverse('core:bill_detail', kwargs={'pk': bill.id})}?download=1")
                except Exception as e:
                    messages.error(request, f"Failed to create bill: {e}")

    else:
        # GET branch: support ?customer=<id>
        customer_id = request.GET.get('customer')
        if customer_id:
            try:
                form = BillForm(initial={'customer': int(customer_id)})
            except Exception:
                form = BillForm()
        else:
            form = BillForm()

        billitem_formset = BillItemFormSet(prefix='items')
        usage_formset = InventoryUsageFormSet(prefix='usage')

    gst_obj = GSTSetting.objects.last()
    gst_percent = float(gst_obj.gst_percent) if gst_obj else 18.0
    return render(request, 'core/billing_create.html', {
        'form': form,
        'formset': billitem_formset,
        'usage_formset': usage_formset,
        'customer_form': customer_form,
        'vehicle_form': vehicle_form,
        'gst_percent': gst_percent,
    })


# --- Generate PDF invoice for a saved bill (ReportLab) ---
@login_required
def bill_print_pdf(request, pk):
    try:
        bill = Bill.objects.select_related('customer', 'vehicle', 'created_by').prefetch_related('items', 'usages').get(pk=pk)
    except Bill.DoesNotExist:
        raise Http404("Bill not found")

    # Create PDF buffer
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    left_margin = 40
    y = height - 40

    # Header
    p.setFont("Helvetica-Bold", 14)
    p.drawString(left_margin, y, "Tyre Retread Invoice")
    p.setFont("Helvetica", 10)
    y -= 20
    p.drawString(left_margin, y, f"Bill ID: {bill.id}")
    p.drawRightString(width - left_margin, y, f"Date: {bill.created_at.strftime('%Y-%m-%d %H:%M')}")
    y -= 20
    p.drawString(left_margin, y, f"Customer: {bill.customer.name}  |  Phone: {bill.customer.phone}")
    if bill.vehicle:
        y -= 15
        p.drawString(left_margin, y, f"Vehicle: {bill.vehicle.registration_number}  Model: {bill.vehicle.model}  Tyre size: {bill.vehicle.tyre_size.name if bill.vehicle.tyre_size else '-'}")

    y -= 30
    p.setFont("Helvetica-Bold", 11)
    p.drawString(left_margin, y, "Items")
    y -= 18
    p.setFont("Helvetica", 10)

    # table header
    p.drawString(left_margin, y, "Item")
    p.drawRightString(width - 300, y, "Qty")
    p.drawRightString(width - 200, y, "Unit ₹")
    p.drawRightString(width - 80, y, "Line ₹")
    y -= 12

    # Tyre items
    for it in bill.items.all():
        if y < 120:  # new page
            p.showPage()
            y = height - 40
        p.drawString(left_margin, y, f"Tyre - {it.tyre_size.name}")
        p.drawRightString(width - 300, y, str(it.quantity))
        p.drawRightString(width - 200, y, f"{it.price:.2f}")
        p.drawRightString(width - 80, y, f"{it.line_total():.2f}")
        y -= 14

    # Consumables
    if bill.usages.exists():
        y -= 6
        p.setFont("Helvetica-Bold", 11)
        p.drawString(left_margin, y, "Consumables")
        p.setFont("Helvetica", 10)
        y -= 14
        for u in bill.usages.all():
            if y < 120:
                p.showPage()
                y = height - 40
            p.drawString(left_margin, y, u.inventory_item.name)
            p.drawRightString(width - 300, y, str(u.quantity_used))
            p.drawRightString(width - 200, y, f"{u.unit_cost:.2f}")
            p.drawRightString(width - 80, y, f"{u.line_cost():.2f}")
            y -= 14

    # Totals and GST
    y -= 20
    p.line(left_margin, y, width - left_margin, y)
    y -= 14
    p.drawRightString(width - 150, y, f"Subtotal: ₹{bill.subtotal:.2f}")
    y -= 16
    gst_percent = GSTSetting.objects.last().gst_percent if GSTSetting.objects.exists() else 18
    p.drawRightString(width - 150, y, f"GST ({gst_percent}%): ₹{bill.gst_amount:.2f}")
    y -= 16
    p.setFont("Helvetica-Bold", 12)
    p.drawRightString(width - 150, y, f"Total: ₹{bill.total:.2f}")

    # Footer
    p.setFont("Helvetica", 8)
    p.drawString(left_margin, 40, f"Generated by TyreRetread System - Bill #{bill.id}")

    p.showPage()
    p.save()
    pdf = buffer.getvalue()
    buffer.close()
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="invoice_{bill.id}.pdf"'
    return response

# -----------------------
# Admin: Sales report (PDF)
# -----------------------
@login_required
@user_passes_test(is_admin)
def sales_report_pdf(request):
    """
    Generate a simple sales report PDF for all bills. Optionally filter by
    ?from=YYYY-MM-DD&to=YYYY-MM-DD
    """
    from_str = request.GET.get('from')
    to_str = request.GET.get('to')
    bills = Bill.objects.select_related('customer', 'created_by').all().order_by('created_at')
    from datetime import datetime
    fmt = '%Y-%m-%d'
    try:
        if from_str:
            dt = datetime.strptime(from_str, fmt)
            bills = bills.filter(created_at__date__gte=dt.date())
        if to_str:
            dt2 = datetime.strptime(to_str, fmt)
            bills = bills.filter(created_at__date__lte=dt2.date())
    except Exception:
        pass

    total_revenue = bills.aggregate(total=Sum('total'))['total'] or 0
    total_gst = bills.aggregate(total=Sum('gst_amount'))['total'] or 0

    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    x = 2*cm
    y = height - 2*cm

    # Header
    p.setFont('Helvetica-Bold', 14)
    p.drawString(x, y, 'Sales Report')
    p.setFont('Helvetica', 10)
    y -= 16
    p.drawString(x, y, f"Date range: {from_str or '-'} to {to_str or '-' }")
    y -= 10
    p.drawString(x, y, f"Generated by: {request.user.username}")
    y -= 20
    p.line(x, y, width - x, y)
    y -= 18

    # Table header
    p.setFont('Helvetica-Bold', 10)
    p.drawString(x, y, '#')
    p.drawString(x + 20, y, 'Customer')
    p.drawString(x + 180, y, 'Created By')
    p.drawString(x + 260, y, 'Subtotal')
    p.drawString(x + 330, y, 'GST')
    p.drawString(x + 380, y, 'Total')
    p.drawString(x + 440, y, 'Date')
    y -= 14
    p.setFont('Helvetica', 10)

    count = 0
    for b in bills:
        if y < 4*cm:
            p.showPage(); y = height - 2*cm
            p.setFont('Helvetica-Bold', 10)
            p.drawString(x, y, '#'); p.drawString(x + 20, y, 'Customer'); p.drawString(x + 180, y, 'Created By')
            p.drawString(x + 260, y, 'Subtotal'); p.drawString(x + 330, y, 'GST'); p.drawString(x + 380, y, 'Total'); p.drawString(x + 440, y, 'Date')
            y -= 14; p.setFont('Helvetica', 10)
        count += 1
        p.drawString(x, y, str(count))
        p.drawString(x + 20, y, (b.customer.name if b.customer else '-')[:22])
        p.drawString(x + 180, y, (b.created_by.username if b.created_by else '-')[:12])
        p.drawRightString(x + 320, y, f"{float(b.subtotal or 0):.2f}")
        p.drawRightString(x + 370, y, f"{float(b.gst_amount or 0):.2f}")
        p.drawRightString(x + 430, y, f"{float(b.total or 0):.2f}")
        p.drawString(x + 440, y, b.created_at.strftime('%Y-%m-%d'))
        y -= 14

    # Totals
    y -= 10
    p.line(x, y, width - x, y)
    y -= 16
    p.setFont('Helvetica-Bold', 11)
    p.drawString(x, y, f"Total Revenue: ₹{float(total_revenue):.2f}")
    y -= 14
    p.drawString(x, y, f"Total GST: ₹{float(total_gst):.2f}")

    p.showPage()
    p.save()
    pdf = buffer.getvalue()
    buffer.close()
    resp = HttpResponse(pdf, content_type='application/pdf')
    resp['Content-Disposition'] = 'attachment; filename="sales_report.pdf"'
    return resp

# -----------------------
# List bills
# -----------------------
@login_required
def billing_list(request):
    if request.user.is_superuser:
        bills = Bill.objects.all().order_by('-created_at')
    elif is_billing_staff(request.user):
        bills = Bill.objects.filter(created_by=request.user).order_by('-created_at')
    else:
        bills = Bill.objects.none()
    return render(request, 'core/billing_list.html', {'bills': bills})

# -----------------------
# Inventory list (with low-stock messages)
# -----------------------
@login_required
def inventory_list(request):
    items_qs = InventoryItem.objects.select_related('supplier').all().order_by('name')
    q = (request.GET.get('q') or '').strip()
    if q:
        from django.db.models import Q
        items_qs = items_qs.filter(Q(name__icontains=q) | Q(supplier__name__icontains=q))
    items = items_qs
    suppliers = Supplier.objects.all().order_by('name')
    low_items = [i for i in items if i.is_low_stock()]
    if low_items and request.user.is_superuser:
        messages.warning(request, f"{len(low_items)} item(s) low in stock — check inventory.")
    form = InventoryItemForm(request.POST or None)
    if request.method == 'POST' and request.user.is_superuser:
        edit_id = request.POST.get('edit_id')
        if edit_id:
            # Update existing item (quantity, unit_cost, and optionally reorder level/name)
            item = get_object_or_404(InventoryItem, pk=edit_id)
            edit_form = InventoryItemForm(data=request.POST, instance=item)
            if edit_form.is_valid():
                edit_form.save()
                messages.success(request, f"Inventory updated for '{item.name}'.")
                return redirect('core:inventory_list')
            else:
                messages.error(request, 'Please correct errors while updating inventory item.')
        else:
            if form.is_valid():
                form.save()
                messages.success(request, 'Inventory item saved.')
                return redirect('core:inventory_list')
            else:
                messages.error(request, 'Please correct errors in inventory form.')
    return render(request, 'core/inventory_list.html', {'items': items, 'low_items': low_items, 'form': form, 'suppliers': suppliers})

# -----------------------
# Suppliers
# -----------------------
@login_required
def supplier_list(request):
    suppliers_qs = Supplier.objects.all().order_by('name')
    q = (request.GET.get('q') or '').strip()
    if q:
        from django.db.models import Q
        suppliers_qs = suppliers_qs.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(contact_number__icontains=q))
    suppliers = suppliers_qs
    form = SupplierForm(request.POST or None)
    if request.method == 'POST' and request.user.is_superuser:
        if form.is_valid():
            form.save()
            messages.success(request, 'Supplier saved.')
            return redirect('core:supplier_list')
        else:
            messages.error(request, 'Please correct errors in supplier form.')
    return render(request, 'core/supplier_list.html', {'suppliers': suppliers, 'form': form})

# -----------------------
# Customers + staff-side create
# -----------------------
@login_required
def customer_list(request):
    """
    Admin: readonly list (admin shouldn't create customers here)
    Billing staff: can view and add customers (POST)
    """
    if request.method == 'POST' and is_billing_staff(request.user):
        # Billing staff adding a customer
        form = CustomerForm(request.POST)
        if form.is_valid():
            c = form.save()
            messages.success(request, f"Customer '{c.name}' created.")
            return redirect('core:customer_list')
        else:
            messages.error(request, "Please correct the customer form errors.")
    else:
        form = CustomerForm()

    if request.user.is_superuser:
        customers = Customer.objects.all().order_by('-created_at')
    elif is_billing_staff(request.user):
        customers = Customer.objects.all().order_by('-created_at')
    else:
        customers = Customer.objects.none()

    return render(request, 'core/customer_list.html', {'customers': customers, 'form': form})

# -----------------------
# Vehicles: staff can add vehicle for a customer
# -----------------------
@login_required
def vehicle_create(request, customer_id):
    cust = get_object_or_404(Customer, id=customer_id)
    # create a small ModelForm on the fly for Vehicle to avoid editing forms.py now
    VehicleForm = modelform_factory(Vehicle, fields=['registration_number', 'model', 'notes'])
    if request.method == 'POST':
        form = VehicleForm(request.POST)
        if form.is_valid():
            v = form.save(commit=False)
            v.customer = cust
            v.save()
            messages.success(request, f"Vehicle '{v.registration_number}' added for {cust.name}.")
            return redirect('core:customer_list')
        else:
            messages.error(request, "Please correct vehicle form errors.")
    else:
        form = VehicleForm()
    return render(request, 'core/vehicle_create.html', {'form': form, 'customer': cust})

# -----------------------
# Tyre size list
# -----------------------
@login_required
def tyre_size_list(request):
    sizes_qs = TyreSize.objects.all().order_by('name')
    q = request.GET.get('q', '').strip()
    if q:
        from django.db.models import Q
        sizes_qs = sizes_qs.filter(Q(name__icontains=q) | Q(notes__icontains=q))
    if request.method == 'POST' and request.user.is_superuser:
        edit_id = request.POST.get('edit_id')
        name = (request.POST.get('name') or '').strip()
        notes = (request.POST.get('notes') or '').strip()
        try:
            base_price = float(request.POST.get('base_price') or 0)
        except ValueError:
            base_price = 0
        if not name or base_price <= 0:
            messages.error(request, 'Provide a valid size and base price.')
        else:
            if edit_id:
                ts = get_object_or_404(TyreSize, pk=edit_id)
                ts.name = name
                ts.base_price = base_price
                ts.notes = notes
                ts.save()
                messages.success(request, 'Tyre size updated.')
            else:
                TyreSize.objects.create(name=name, base_price=base_price, notes=notes)
                messages.success(request, 'Tyre size added.')
            return redirect('core:tyre_size_list')
    return render(request, 'core/tyre_size_list.html', {'sizes': sizes_qs})

@login_required
def inventory_unit_cost(request, pk):
    """
    AJAX endpoint: returns JSON with unit_cost for InventoryItem with id=pk.
    Used by billing_create JS to auto-fill unit_cost fields in the usage formset.
    """
    try:
        inv = InventoryItem.objects.get(pk=pk)
    except InventoryItem.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    return JsonResponse({'unit_cost': float(inv.unit_cost)})

@login_required
def inventory_detail_api(request, pk):
    try:
        inv = InventoryItem.objects.get(pk=pk)
    except InventoryItem.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    return JsonResponse({'unit_cost': float(inv.unit_cost), 'quantity': inv.quantity})

# --------------------------------------
# Inline create APIs for billing page
# --------------------------------------
@login_required
def customer_create_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    if not (request.user.is_superuser or is_billing_staff(request.user)):
        return JsonResponse({'error': 'Forbidden'}, status=403)
    name = (request.POST.get('name') or '').strip()
    phone = (request.POST.get('phone') or '').strip()
    email = (request.POST.get('email') or '').strip()
    address = (request.POST.get('address') or '').strip()
    if not name or not phone:
        return JsonResponse({'error': 'Name and phone are required'}, status=400)
    # Validate using CustomerForm for consistent rules
    from .forms import CustomerForm
    form = CustomerForm(data={'name': name, 'phone': phone, 'email': email, 'address': address})
    if not form.is_valid():
        # return first error message
        for field, errs in form.errors.items():
            return JsonResponse({'error': errs[0]}, status=400)
    c = form.save()
    return JsonResponse({'id': c.id, 'label': f"{c.name} — {c.phone}"})

@login_required
def vehicle_create_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    if not (request.user.is_superuser or is_billing_staff(request.user)):
        return JsonResponse({'error': 'Forbidden'}, status=403)
    try:
        customer_id = int(request.POST.get('customer_id') or '0')
    except ValueError:
        customer_id = 0
    if not customer_id:
        return JsonResponse({'error': 'customer_id is required'}, status=400)
    cust = get_object_or_404(Customer, id=customer_id)
    reg = (request.POST.get('registration_number') or '').strip()
    model = (request.POST.get('model') or '').strip()
    notes = (request.POST.get('notes') or '').strip()
    tyre_size_id = request.POST.get('tyre_size')
    tyre = None
    if tyre_size_id:
        try:
            tyre = TyreSize.objects.get(pk=int(tyre_size_id))
        except (TyreSize.DoesNotExist, ValueError, TypeError):
            tyre = None
    if not reg:
        return JsonResponse({'error': 'registration_number is required'}, status=400)
    v = Vehicle.objects.create(customer=cust, registration_number=reg, model=model, notes=notes, tyre_size=tyre)
    label = f"{v.registration_number} — {v.model}" if v.model else v.registration_number
    return JsonResponse({'id': v.id, 'label': label})

@login_required
def bill_detail(request, pk):
    bill = get_object_or_404(Bill, pk=pk)
    gst_percent = GSTSetting.objects.last().gst_percent if GSTSetting.objects.exists() else 18
    return render(request, 'core/bill_detail.html', {'bill': bill, 'gst_percent': gst_percent})
