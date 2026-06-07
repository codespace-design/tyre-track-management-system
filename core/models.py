from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

# --- Tyre sizes and base price ---
class TyreSize(models.Model):
    name = models.CharField(max_length=50)        # e.g. "205/55R16"
    base_price = models.DecimalField(max_digits=10, decimal_places=2)  # price per tyre (without GST)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.name} - ₹{self.base_price}"


# --- GST setting (global) ---
class GSTSetting(models.Model):
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18.00)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.gst_percent}%"


# --- Supplier ---
class Supplier(models.Model):
    name = models.CharField(max_length=200)
    contact_number = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


# --- Inventory item (consumables & stock) ---
class InventoryItem(models.Model):
    name = models.CharField(max_length=200)
    quantity = models.IntegerField(default=0)
    reorder_level = models.IntegerField(default=5)   # threshold for low-stock alert
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    last_updated = models.DateTimeField(auto_now=True)

    def is_low_stock(self):
        return self.quantity <= self.reorder_level

    def __str__(self):
        return f"{self.name} ({self.quantity})"


# --- Customer ---
class Customer(models.Model):
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - {self.phone}"


# TyreSize (make sure this exists)
class TyreSize(models.Model):
    name = models.CharField(max_length=50)        # e.g. "205/55R16"
    base_price = models.DecimalField(max_digits=10, decimal_places=2)  # price per tyre (without GST)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.name} - ₹{self.base_price}"


# Vehicle: now store tyre_size optionally
class Vehicle(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='vehicles')
    registration_number = models.CharField(max_length=50)
    model = models.CharField(max_length=200, blank=True)
    tyre_size = models.ForeignKey(TyreSize, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        size = self.tyre_size.name if self.tyre_size else ''
        return f"{self.registration_number} ({self.customer.name}) {('- ' + size) if size else ''}"


# --- Billing staff profile (signup requests + approval) ---
class BillingStaffProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    phone = models.CharField(max_length=30, blank=True)
    approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {'Approved' if self.approved else 'Pending'}"


# --- Bill (header) ---
class Bill(models.Model):
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='bills')
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    remarks = models.TextField(blank=True)

    def __str__(self):
        return f"Bill #{self.id} - ₹{self.total}"


# --- Bill item (each tyre processed) ---
class BillItem(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='items')
    tyre_size = models.ForeignKey(TyreSize, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)  # unit price at time of billing (excluding GST)
    processed = models.BooleanField(default=False)  # tyre processed status

    def line_total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.tyre_size} x {self.quantity} - Processed: {self.processed}"


# --- Inventory usage per bill (consumables used) ---
class InventoryUsage(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='usages')
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT)
    quantity_used = models.IntegerField(default=0)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def line_cost(self):
        return self.unit_cost * self.quantity_used

    def __str__(self):
        return f"{self.inventory_item.name} x {self.quantity_used} (Bill #{self.bill.id})"


# --- Inventory alerts for low stock (admin acknowledges) ---
class InventoryAlert(models.Model):
    inventory_item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE)
    quantity = models.IntegerField()                # quantity at time of alert
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged = models.BooleanField(default=False)

    def __str__(self):
        return f"ALERT: {self.inventory_item.name} low ({self.quantity})"
