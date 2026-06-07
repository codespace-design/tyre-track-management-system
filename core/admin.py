from django.contrib import admin
from .models import (
    TyreSize, GSTSetting, Supplier, InventoryItem, Customer, Vehicle,
    BillingStaffProfile, Bill, BillItem, InventoryUsage, InventoryAlert
)

admin.site.register(TyreSize)
admin.site.register(GSTSetting)
admin.site.register(Supplier)
admin.site.register(InventoryItem)
admin.site.register(Customer)
admin.site.register(Vehicle)
admin.site.register(BillingStaffProfile)

class BillItemInline(admin.TabularInline):
    model = BillItem
    extra = 0

@admin.register(Bill)
class BillAdmin(admin.ModelAdmin):
    list_display = ('id', 'customer', 'created_by', 'created_at', 'total')
    inlines = [BillItemInline]

@admin.register(InventoryUsage)
class InventoryUsageAdmin(admin.ModelAdmin):
    list_display = ('bill', 'inventory_item', 'quantity_used', 'unit_cost', 'created_at')
    readonly_fields = ('created_at',)

@admin.register(InventoryAlert)
class InventoryAlertAdmin(admin.ModelAdmin):
    list_display = ('inventory_item', 'quantity', 'created_at', 'acknowledged')
    list_filter = ('acknowledged',)
    actions = ['acknowledge']

    def acknowledge(self, request, queryset):
        updated = queryset.update(acknowledged=True)
        self.message_user(request, f"{updated} alert(s) acknowledged.")
    acknowledge.short_description = "Acknowledge selected alerts"
