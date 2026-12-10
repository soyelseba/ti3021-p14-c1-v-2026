"""Modelo POO y repositorios Oracle basado en el diagrama entregado.

Arquitectura: Clase de dominio -> ClaseRepositorio -> Database -> OracleDB
Dependencias: pip install oracledb python-dotenv requests argon2-cffi flet
Variables .env: user, password, dsn, weatherapi_token
"""
from __future__ import annotations

import os
import re
import asyncio
from datetime import date
from decimal import Decimal
from typing import Optional

import oracledb
import requests
import flet as ft
from getpass import getpass
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from requests import Response
from dotenv import load_dotenv

load_dotenv()


# ============================================================
# CONEXION A BASE DE DATOS
# ============================================================
class Database:
    def __init__(self, user: str, password: str, dsn: str):
        self.__user = user
        self.__password = password
        self.__dsn = dsn

    def get_connection(self) -> oracledb.Connection:
        if not self.__user or not self.__password or not self.__dsn:
            raise ValueError("Faltan las variables user, password o dsn en el archivo .env")
        return oracledb.connect(
            user=self.__user,
            password=self.__password,
            dsn=self.__dsn,
        )


database = Database(
    user=os.getenv("user"),
    password=os.getenv("password"),
    dsn=os.getenv("dsn"),
)


# ============================================================
# CLASES DE DOMINIO
# ============================================================
class Empleado:
    def __init__(self, id_empleado: int, nombre: str, direccion: str, telefono: str,
                 correo_electronico: str, fecha_inicio_contrato: date, salario: Decimal,
                 nombre_usuario: str, contrasena_hash: str, rol: str):
        self.__id_empleado = id_empleado
        self.__nombre = nombre
        self.__direccion = direccion
        self.__telefono = telefono
        self.__correo_electronico = correo_electronico
        self.__fecha_inicio_contrato = fecha_inicio_contrato
        self.__salario = Decimal(salario)
        self.__nombre_usuario = nombre_usuario
        self.__contrasena_hash = contrasena_hash
        self.__rol = rol

    def obtener_id_empleado(self): return self.__id_empleado
    def obtener_nombre(self): return self.__nombre
    def obtener_direccion(self): return self.__direccion
    def obtener_telefono(self): return self.__telefono
    def obtener_correo_electronico(self): return self.__correo_electronico
    def obtener_fecha_inicio_contrato(self): return self.__fecha_inicio_contrato
    def obtener_salario(self): return self.__salario
    def obtener_nombre_usuario(self): return self.__nombre_usuario
    def obtener_contrasena_hash(self): return self.__contrasena_hash
    def obtener_rol(self): return self.__rol

    def actualizar_datos(self, direccion: str, telefono: str, correo: str):
        self.__direccion = direccion
        self.__telefono = telefono
        self.__correo_electronico = correo

    def autenticar(self, contrasena: str) -> bool:
        return ServicioAutenticacion.verificar_contrasena(
            self.__contrasena_hash, contrasena
        )

    def tiene_permiso(self, modulo: str) -> bool:
        permisos = {
            "ADMINISTRADOR": {"EMPLEADOS", "DEPARTAMENTOS", "PROYECTOS", "REPORTES"},
            "GERENTE": {"DEPARTAMENTOS", "PROYECTOS", "TIEMPOS"},
            "EMPLEADO": {"TIEMPOS"},
        }
        return modulo.upper() in permisos.get(self.__rol.upper(), set())

    def registrar_tiempo(self, id_registro: int, proyecto_id: int, fecha: date,
                          horas: Decimal, descripcion: str) -> "RegistroTiempo":
        return RegistroTiempo(id_registro, fecha, horas, descripcion,
                              self.__id_empleado, proyecto_id)


class Administrador(Empleado):
    def __init__(self, id_empleado: int, nombre: str, direccion: str, telefono: str,
                 correo_electronico: str, fecha_inicio_contrato: date, salario: Decimal,
                 nombre_usuario: str, contrasena_hash: str, rol: str,
                 area_administrada: str):
        super().__init__(id_empleado, nombre, direccion, telefono, correo_electronico,
                         fecha_inicio_contrato, salario, nombre_usuario, contrasena_hash, rol)
        self.__area_administrada = area_administrada

    def obtener_area_administrada(self): return self.__area_administrada

    def generar_reporte(self, id_reporte: int, tipo: str, contenido: str) -> "Reporte":
        return Reporte(id_reporte, tipo, date.today(), contenido)


class Gerente(Empleado):
    def __init__(self, id_empleado: int, nombre: str, direccion: str, telefono: str,
                 correo_electronico: str, fecha_inicio_contrato: date, salario: Decimal,
                 nombre_usuario: str, contrasena_hash: str, rol: str,
                 fecha_asignacion: date):
        super().__init__(id_empleado, nombre, direccion, telefono, correo_electronico,
                         fecha_inicio_contrato, salario, nombre_usuario, contrasena_hash, rol)
        self.__fecha_asignacion = fecha_asignacion

    def obtener_fecha_asignacion(self): return self.__fecha_asignacion


class Departamento:
    def __init__(self, id_departamento: int, nombre: str, gerente_id: Optional[int] = None):
        self.__id_departamento = id_departamento
        self.__nombre = nombre
        self.__gerente_id = gerente_id

    def obtener_id_departamento(self): return self.__id_departamento
    def obtener_nombre(self): return self.__nombre
    def obtener_gerente_id(self): return self.__gerente_id
    def asignar_gerente(self, gerente_id: int): self.__gerente_id = gerente_id


class Proyecto:
    ESTADOS_VALIDOS = ("PLANIFICADO", "EN PROGRESO", "FINALIZADO", "CANCELADO")

    def __init__(self, id_proyecto: int, nombre: str, descripcion: str,
                 fecha_inicio: date, estado: str, pais: str, ciudad: str,
                 direccion: str, latitud: Optional[Decimal],
                 longitud: Optional[Decimal], zona_horaria: str):
        self.__id_proyecto = id_proyecto
        self.__nombre = nombre
        self.__descripcion = descripcion
        self.__fecha_inicio = fecha_inicio
        self.__estado = estado.strip().upper()
        if not self.__estado:
            raise ValueError("El estado del proyecto es obligatorio")
        self.__pais = pais
        self.__ciudad = ciudad
        self.__direccion = direccion
        self.__latitud = Decimal(latitud) if latitud is not None else None
        self.__longitud = Decimal(longitud) if longitud is not None else None
        self.__zona_horaria = zona_horaria
        self.__validar_ubicacion()

    def __validar_ubicacion(self):
        if not self.__pais.strip():
            raise ValueError("El pais del proyecto es obligatorio")
        if not self.__ciudad.strip():
            raise ValueError("La ciudad del proyecto es obligatoria")
        if (self.__latitud is None) != (self.__longitud is None):
            raise ValueError("Debe ingresar ambas coordenadas o dejar ambas vacias")
        if (self.__latitud is not None and
                not Decimal("-90") <= self.__latitud <= Decimal("90")):
            raise ValueError("La latitud debe estar entre -90 y 90")
        if (self.__longitud is not None and
                not Decimal("-180") <= self.__longitud <= Decimal("180")):
            raise ValueError("La longitud debe estar entre -180 y 180")

    def obtener_id_proyecto(self): return self.__id_proyecto
    def obtener_nombre(self): return self.__nombre
    def obtener_descripcion(self): return self.__descripcion
    def obtener_fecha_inicio(self): return self.__fecha_inicio
    def obtener_estado(self): return self.__estado
    def obtener_pais(self): return self.__pais
    def obtener_ciudad(self): return self.__ciudad
    def obtener_direccion(self): return self.__direccion
    def obtener_latitud(self): return self.__latitud
    def obtener_longitud(self): return self.__longitud
    def obtener_zona_horaria(self): return self.__zona_horaria

    def actualizar_datos(self, nombre: str, descripcion: str, fecha_inicio: date,
                          estado: str):
        self.__nombre = nombre
        self.__descripcion = descripcion
        self.__fecha_inicio = fecha_inicio
        estado_normalizado = estado.strip().upper()
        if not estado_normalizado:
            raise ValueError("El estado del proyecto es obligatorio")
        self.__estado = estado_normalizado

    def actualizar_ubicacion(self, pais: str, ciudad: str, direccion: str,
                              latitud: Optional[Decimal],
                              longitud: Optional[Decimal], zona_horaria: str):
        self.__pais = pais
        self.__ciudad = ciudad
        self.__direccion = direccion
        self.__latitud = Decimal(latitud) if latitud is not None else None
        self.__longitud = Decimal(longitud) if longitud is not None else None
        self.__zona_horaria = zona_horaria
        self.__validar_ubicacion()

    def obtener_coordenadas(self) -> tuple[Optional[Decimal], Optional[Decimal]]:
        return self.__latitud, self.__longitud


class RegistroTiempo:
    def __init__(self, id_registro: int, fecha: date, horas_trabajadas: Decimal,
                 descripcion_tarea: str, empleado_id: int, proyecto_id: int):
        self.__id_registro = id_registro
        self.__fecha = fecha
        self.__horas_trabajadas = Decimal(horas_trabajadas)
        self.__descripcion_tarea = descripcion_tarea
        self.__empleado_id = empleado_id
        self.__proyecto_id = proyecto_id
        if not self.validar_horas():
            raise ValueError("Las horas trabajadas deben ser mayores que 0 y menores o iguales a 24")

    def obtener_id_registro(self): return self.__id_registro
    def obtener_fecha(self): return self.__fecha
    def obtener_horas_trabajadas(self): return self.__horas_trabajadas
    def obtener_descripcion_tarea(self): return self.__descripcion_tarea
    def obtener_empleado_id(self): return self.__empleado_id
    def obtener_proyecto_id(self): return self.__proyecto_id
    def validar_horas(self): return Decimal("0") < self.__horas_trabajadas <= Decimal("24")
    def obtener_resumen(self):
        return f"{self.__fecha}: {self.__horas_trabajadas} horas - {self.__descripcion_tarea}"


class Reporte:
    def __init__(self, id_reporte: int, tipo: str, fecha_generacion: date, contenido: str):
        self.__id_reporte = id_reporte
        self.__tipo = tipo
        self.__fecha_generacion = fecha_generacion
        self.__contenido = contenido

    def obtener_id_reporte(self): return self.__id_reporte
    def obtener_tipo(self): return self.__tipo
    def obtener_fecha_generacion(self): return self.__fecha_generacion
    def obtener_contenido(self): return self.__contenido
    def generar_contenido(self): return self.__contenido


# ============================================================
# APOYO PARA REPOSITORIOS
# ============================================================
class RepositorioBase:
    @staticmethod
    def _cerrar(cursor=None, connection=None):
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()


class EmpleadoRepository(RepositorioBase):
    def crear_tabla(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""CREATE TABLE EMPLEADOS(
                id_empleado NUMBER PRIMARY KEY,
                nombre VARCHAR2(100) NOT NULL,
                direccion VARCHAR2(200), telefono VARCHAR2(30),
                correo_electronico VARCHAR2(150) UNIQUE NOT NULL,
                fecha_inicio_contrato DATE NOT NULL,
                salario NUMBER(12,2) CHECK (salario >= 0),
                nombre_usuario VARCHAR2(60) UNIQUE NOT NULL,
                contrasena_hash VARCHAR2(255) NOT NULL,
                rol VARCHAR2(30) NOT NULL
            )""")
            connection.commit()
        finally: self._cerrar(cursor, connection)

    def guardar(self, connection, e: Empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("""INSERT INTO EMPLEADOS VALUES
                (:id, :nombre, :direccion, :telefono, :correo, :fecha, :salario,
                 :usuario, :hash, :rol)""",
                {"id": e.obtener_id_empleado(), "nombre": e.obtener_nombre(),
                 "direccion": e.obtener_direccion(), "telefono": e.obtener_telefono(),
                 "correo": e.obtener_correo_electronico(),
                 "fecha": e.obtener_fecha_inicio_contrato(), "salario": e.obtener_salario(),
                 "usuario": e.obtener_nombre_usuario(), "hash": e.obtener_contrasena_hash(),
                 "rol": e.obtener_rol()})
            connection.commit()
        except Exception:
            connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def obtener_siguiente_id(self, connection) -> int:
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT NVL(MAX(id_empleado), 0) + 1 FROM EMPLEADOS")
            return int(cursor.fetchone()[0])
        finally:
            self._cerrar(cursor, connection)

    def buscar_por_usuario(self, connection, nombre_usuario: str):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT id_empleado, nombre, direccion, telefono, correo_electronico,
                       fecha_inicio_contrato, salario, nombre_usuario,
                       contrasena_hash, rol FROM EMPLEADOS
                WHERE UPPER(nombre_usuario)=UPPER(:usuario)""",
                {"usuario": nombre_usuario})
            fila = cursor.fetchone()
            return self._desde_fila(fila) if fila else None
        finally:
            self._cerrar(cursor, connection)

    def actualizar_hash_contrasena(self, connection, id_empleado: int,
                                    nuevo_hash: str) -> bool:
        cursor = connection.cursor()
        try:
            cursor.execute("""UPDATE EMPLEADOS SET contrasena_hash=:hash
                WHERE id_empleado=:id""",
                {"hash": nuevo_hash, "id": id_empleado})
            connection.commit()
            return cursor.rowcount > 0
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)

    @staticmethod
    def _desde_fila(row): return Empleado(*row)

    def listar(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT id_empleado, nombre, direccion, telefono, correo_electronico,
                       fecha_inicio_contrato, salario, nombre_usuario,
                       contrasena_hash, rol
                FROM EMPLEADOS ORDER BY id_empleado""")
            return [self._desde_fila(r) for r in cursor.fetchall()]
        finally: self._cerrar(cursor, connection)

    def buscar_por_id(self, connection, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT id_empleado, nombre, direccion, telefono, correo_electronico,
                       fecha_inicio_contrato, salario, nombre_usuario,
                       contrasena_hash, rol
                FROM EMPLEADOS WHERE id_empleado=:id""", {"id": id_empleado})
            row = cursor.fetchone()
            return self._desde_fila(row) if row else None
        finally: self._cerrar(cursor, connection)

    def actualizar(self, connection, e: Empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("""UPDATE EMPLEADOS SET nombre=:nombre, direccion=:direccion,
                telefono=:telefono, correo_electronico=:correo, fecha_inicio_contrato=:fecha,
                salario=:salario, nombre_usuario=:usuario, contrasena_hash=:hash, rol=:rol
                WHERE id_empleado=:id""",
                {"id": e.obtener_id_empleado(), "nombre": e.obtener_nombre(),
                 "direccion": e.obtener_direccion(), "telefono": e.obtener_telefono(),
                 "correo": e.obtener_correo_electronico(), "fecha": e.obtener_fecha_inicio_contrato(),
                 "salario": e.obtener_salario(), "usuario": e.obtener_nombre_usuario(),
                 "hash": e.obtener_contrasena_hash(), "rol": e.obtener_rol()})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def eliminar(self, connection, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("DELETE FROM EMPLEADOS WHERE id_empleado=:id", {"id": id_empleado})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)


class AdministradorRepository(RepositorioBase):
    def crear_tabla(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""CREATE TABLE ADMINISTRADORES(
                id_empleado NUMBER PRIMARY KEY REFERENCES EMPLEADOS(id_empleado) ON DELETE CASCADE,
                area_administrada VARCHAR2(100) NOT NULL)""")
            connection.commit()
        finally: self._cerrar(cursor, connection)

    def guardar(self, connection, a: Administrador):
        cursor = connection.cursor()
        try:
            cursor.execute("INSERT INTO ADMINISTRADORES VALUES (:id,:area)",
                           {"id": a.obtener_id_empleado(), "area": a.obtener_area_administrada()})
            connection.commit()
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def buscar_por_id(self, connection, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT e.id_empleado, e.nombre, e.direccion, e.telefono,
                e.correo_electronico, e.fecha_inicio_contrato, e.salario,
                e.nombre_usuario, e.contrasena_hash, e.rol, a.area_administrada FROM EMPLEADOS e JOIN ADMINISTRADORES a
                ON e.id_empleado=a.id_empleado WHERE e.id_empleado=:id""", {"id": id_empleado})
            r = cursor.fetchone(); return Administrador(*r) if r else None
        finally: self._cerrar(cursor, connection)

    def listar(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT e.id_empleado, e.nombre, e.direccion, e.telefono,
                e.correo_electronico, e.fecha_inicio_contrato, e.salario,
                e.nombre_usuario, e.contrasena_hash, e.rol, a.area_administrada FROM EMPLEADOS e JOIN ADMINISTRADORES a
                ON e.id_empleado=a.id_empleado ORDER BY e.id_empleado""")
            return [Administrador(*r) for r in cursor.fetchall()]
        finally: self._cerrar(cursor, connection)

    def actualizar(self, connection, a: Administrador):
        cursor = connection.cursor()
        try:
            cursor.execute("UPDATE ADMINISTRADORES SET area_administrada=:area WHERE id_empleado=:id",
                           {"area": a.obtener_area_administrada(), "id": a.obtener_id_empleado()})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def eliminar(self, connection, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("DELETE FROM ADMINISTRADORES WHERE id_empleado=:id", {"id": id_empleado})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)


class GerenteRepository(RepositorioBase):
    def crear_tabla(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""CREATE TABLE GERENTES(
                id_empleado NUMBER PRIMARY KEY REFERENCES EMPLEADOS(id_empleado) ON DELETE CASCADE,
                fecha_asignacion DATE NOT NULL)""")
            connection.commit()
        finally: self._cerrar(cursor, connection)

    def guardar(self, connection, g: Gerente):
        cursor = connection.cursor()
        try:
            cursor.execute("INSERT INTO GERENTES VALUES (:id,:fecha)",
                           {"id": g.obtener_id_empleado(), "fecha": g.obtener_fecha_asignacion()})
            connection.commit()
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def buscar_por_id(self, connection, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT e.id_empleado, e.nombre, e.direccion, e.telefono,
                e.correo_electronico, e.fecha_inicio_contrato, e.salario,
                e.nombre_usuario, e.contrasena_hash, e.rol, g.fecha_asignacion FROM EMPLEADOS e JOIN GERENTES g
                ON e.id_empleado=g.id_empleado WHERE e.id_empleado=:id""", {"id": id_empleado})
            r=cursor.fetchone(); return Gerente(*r) if r else None
        finally: self._cerrar(cursor, connection)

    def listar(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT e.id_empleado, e.nombre, e.direccion, e.telefono,
                e.correo_electronico, e.fecha_inicio_contrato, e.salario,
                e.nombre_usuario, e.contrasena_hash, e.rol, g.fecha_asignacion FROM EMPLEADOS e JOIN GERENTES g
                ON e.id_empleado=g.id_empleado ORDER BY e.id_empleado""")
            return [Gerente(*r) for r in cursor.fetchall()]
        finally: self._cerrar(cursor, connection)

    def actualizar(self, connection, g: Gerente):
        cursor=connection.cursor()
        try:
            cursor.execute("UPDATE GERENTES SET fecha_asignacion=:fecha WHERE id_empleado=:id",
                           {"fecha":g.obtener_fecha_asignacion(), "id":g.obtener_id_empleado()})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def eliminar(self, connection, id_empleado):
        cursor=connection.cursor()
        try:
            cursor.execute("DELETE FROM GERENTES WHERE id_empleado=:id", {"id":id_empleado})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)


class DepartamentoRepository(RepositorioBase):
    def crear_tabla(self, connection):
        cursor=connection.cursor()
        try:
            cursor.execute("""CREATE TABLE DEPARTAMENTOS(
                id_departamento NUMBER PRIMARY KEY, nombre VARCHAR2(100) NOT NULL,
                gerente_id NUMBER UNIQUE REFERENCES GERENTES(id_empleado))""")
            cursor.execute("""CREATE TABLE DEPARTAMENTO_EMPLEADO(
                id_departamento NUMBER REFERENCES DEPARTAMENTOS(id_departamento) ON DELETE CASCADE,
                id_empleado NUMBER REFERENCES EMPLEADOS(id_empleado) ON DELETE CASCADE,
                CONSTRAINT pk_departamento_empleado PRIMARY KEY(id_departamento,id_empleado))""")
            connection.commit()
        finally: self._cerrar(cursor, connection)

    def guardar(self, connection, departamento: Departamento):
        cursor=connection.cursor()
        try:
            cursor.execute("INSERT INTO DEPARTAMENTOS VALUES (:id,:nombre,:gerente)",
                           {"id":departamento.obtener_id_departamento(),"nombre":departamento.obtener_nombre(),
                            "gerente":departamento.obtener_gerente_id()})
            connection.commit()
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def buscar_por_id(self, connection, id_departamento):
        cursor=connection.cursor()
        try:
            cursor.execute("SELECT * FROM DEPARTAMENTOS WHERE id_departamento=:id", {"id":id_departamento})
            r=cursor.fetchone(); return Departamento(*r) if r else None
        finally: self._cerrar(cursor, connection)

    def listar(self, connection):
        cursor=connection.cursor()
        try:
            cursor.execute("SELECT * FROM DEPARTAMENTOS ORDER BY id_departamento")
            return [Departamento(*r) for r in cursor.fetchall()]
        finally: self._cerrar(cursor, connection)

    def actualizar(self, connection, d: Departamento):
        cursor=connection.cursor()
        try:
            cursor.execute("UPDATE DEPARTAMENTOS SET nombre=:nombre,gerente_id=:gerente WHERE id_departamento=:id",
                {"nombre":d.obtener_nombre(),"gerente":d.obtener_gerente_id(),"id":d.obtener_id_departamento()})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def eliminar(self, connection, id_departamento):
        cursor=connection.cursor()
        try:
            cursor.execute("DELETE FROM DEPARTAMENTOS WHERE id_departamento=:id", {"id":id_departamento})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def asignar_empleado(self, connection, id_departamento, id_empleado):
        cursor=connection.cursor()
        try:
            cursor.execute("INSERT INTO DEPARTAMENTO_EMPLEADO VALUES (:d,:e)", {"d":id_departamento,"e":id_empleado})
            connection.commit()
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def desasignar_empleado(self, connection, id_departamento, id_empleado):
        cursor=connection.cursor()
        try:
            cursor.execute("DELETE FROM DEPARTAMENTO_EMPLEADO WHERE id_departamento=:d AND id_empleado=:e",
                           {"d":id_departamento,"e":id_empleado})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)


class ProyectoRepository(RepositorioBase):
    COLUMNAS = """id_proyecto, nombre, descripcion, fecha_inicio, estado,
                   pais, ciudad, direccion, latitud, longitud, zona_horaria"""

    def crear_tabla(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute("""CREATE TABLE PROYECTOS(
                id_proyecto NUMBER PRIMARY KEY,
                nombre VARCHAR2(100) NOT NULL,
                descripcion VARCHAR2(500),
                fecha_inicio DATE NOT NULL,
                estado VARCHAR2(30) NOT NULL,
                CONSTRAINT ck_proyecto_estado CHECK (
                    estado IN ('PLANIFICADO', 'EN PROGRESO', 'FINALIZADO', 'CANCELADO')
                ),
                pais VARCHAR2(100) NOT NULL,
                ciudad VARCHAR2(100) NOT NULL,
                direccion VARCHAR2(250),
                latitud NUMBER(10,7),
                longitud NUMBER(10,7),
                zona_horaria VARCHAR2(50) NOT NULL,
                CONSTRAINT ck_proyecto_latitud CHECK(latitud BETWEEN -90 AND 90),
                CONSTRAINT ck_proyecto_longitud CHECK(longitud BETWEEN -180 AND 180)
            )""")
            cursor.execute("""CREATE TABLE PROYECTO_EMPLEADO(
                id_proyecto NUMBER REFERENCES PROYECTOS(id_proyecto) ON DELETE CASCADE,
                id_empleado NUMBER REFERENCES EMPLEADOS(id_empleado) ON DELETE CASCADE,
                CONSTRAINT pk_proyecto_empleado PRIMARY KEY(id_proyecto,id_empleado))""")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)

    def obtener_estados_permitidos(self, connection) -> list[str]:
        """Lee CK_PROYECTO_ESTADO directamente desde Oracle."""
        cursor = connection.cursor()
        try:
            cursor.execute("""SELECT SEARCH_CONDITION_VC
                FROM USER_CONSTRAINTS
                WHERE TABLE_NAME = 'PROYECTOS'
                  AND CONSTRAINT_NAME = 'CK_PROYECTO_ESTADO'
                  AND CONSTRAINT_TYPE = 'C'""")
            fila = cursor.fetchone()
            if not fila or not fila[0]:
                return list(Proyecto.ESTADOS_VALIDOS)
            valores = re.findall(r"'([^']+)'", fila[0])
            estados = []
            for valor in valores:
                normalizado = valor.strip().upper()
                if normalizado and normalizado not in estados:
                    estados.append(normalizado)
            return estados or list(Proyecto.ESTADOS_VALIDOS)
        except oracledb.Error:
            return list(Proyecto.ESTADOS_VALIDOS)
        finally:
            self._cerrar(cursor, connection)

    def obtener_siguiente_id(self, connection) -> int:
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT NVL(MAX(id_proyecto), 0) + 1 FROM PROYECTOS")
            return int(cursor.fetchone()[0])
        finally:
            self._cerrar(cursor, connection)

    def guardar(self, connection, proyecto: Proyecto):
        cursor = connection.cursor()
        try:
            cursor.execute("""INSERT INTO PROYECTOS(
                id_proyecto, nombre, descripcion, fecha_inicio, estado,
                pais, ciudad, direccion, latitud, longitud, zona_horaria
            ) VALUES (
                :id, :nombre, :descripcion, :fecha, :estado,
                :pais, :ciudad, :direccion, :latitud, :longitud, :zona_horaria
            )""", self._parametros(proyecto))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)

    @staticmethod
    def _parametros(proyecto: Proyecto):
        return {
            "id": proyecto.obtener_id_proyecto(),
            "nombre": proyecto.obtener_nombre(),
            "descripcion": proyecto.obtener_descripcion(),
            "fecha": proyecto.obtener_fecha_inicio(),
            "estado": proyecto.obtener_estado(),
            "pais": proyecto.obtener_pais(),
            "ciudad": proyecto.obtener_ciudad(),
            "direccion": proyecto.obtener_direccion(),
            "latitud": proyecto.obtener_latitud(),
            "longitud": proyecto.obtener_longitud(),
            "zona_horaria": proyecto.obtener_zona_horaria(),
        }

    @staticmethod
    def _desde_fila(fila):
        return Proyecto(*fila)

    def buscar_por_id(self, connection, id_proyecto):
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"SELECT {self.COLUMNAS} FROM PROYECTOS WHERE id_proyecto=:id",
                {"id": id_proyecto},
            )
            fila = cursor.fetchone()
            return self._desde_fila(fila) if fila else None
        finally:
            self._cerrar(cursor, connection)

    def listar(self, connection):
        cursor = connection.cursor()
        try:
            cursor.execute(f"SELECT {self.COLUMNAS} FROM PROYECTOS ORDER BY id_proyecto")
            return [self._desde_fila(fila) for fila in cursor.fetchall()]
        finally:
            self._cerrar(cursor, connection)

    def buscar_por_pais(self, connection, pais: str):
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"""SELECT {self.COLUMNAS} FROM PROYECTOS
                    WHERE UPPER(pais)=UPPER(:pais) ORDER BY ciudad, nombre""",
                {"pais": pais},
            )
            return [self._desde_fila(fila) for fila in cursor.fetchall()]
        finally:
            self._cerrar(cursor, connection)

    def buscar_por_ciudad(self, connection, pais: str, ciudad: str):
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"""SELECT {self.COLUMNAS} FROM PROYECTOS
                    WHERE UPPER(pais)=UPPER(:pais)
                    AND UPPER(ciudad)=UPPER(:ciudad)
                    ORDER BY nombre""",
                {"pais": pais, "ciudad": ciudad},
            )
            return [self._desde_fila(fila) for fila in cursor.fetchall()]
        finally:
            self._cerrar(cursor, connection)

    def buscar_en_area(self, connection, latitud_min: Decimal,
                        latitud_max: Decimal, longitud_min: Decimal,
                        longitud_max: Decimal):
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"""SELECT {self.COLUMNAS} FROM PROYECTOS
                    WHERE latitud BETWEEN :lat_min AND :lat_max
                    AND longitud BETWEEN :lon_min AND :lon_max
                    ORDER BY pais, ciudad, nombre""",
                {"lat_min": latitud_min, "lat_max": latitud_max,
                 "lon_min": longitud_min, "lon_max": longitud_max},
            )
            return [self._desde_fila(fila) for fila in cursor.fetchall()]
        finally:
            self._cerrar(cursor, connection)

    def actualizar(self, connection, proyecto: Proyecto):
        cursor = connection.cursor()
        try:
            cursor.execute("""UPDATE PROYECTOS SET
                nombre=:nombre, descripcion=:descripcion, fecha_inicio=:fecha,
                estado=:estado, pais=:pais, ciudad=:ciudad, direccion=:direccion,
                latitud=:latitud, longitud=:longitud, zona_horaria=:zona_horaria
                WHERE id_proyecto=:id""", self._parametros(proyecto))
            connection.commit()
            return cursor.rowcount > 0
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)

    def eliminar(self, connection, id_proyecto):
        cursor = connection.cursor()
        try:
            cursor.execute("DELETE FROM PROYECTOS WHERE id_proyecto=:id", {"id": id_proyecto})
            connection.commit()
            return cursor.rowcount > 0
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)

    def asignar_empleado(self, connection, id_proyecto, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("INSERT INTO PROYECTO_EMPLEADO VALUES (:p,:e)",
                           {"p": id_proyecto, "e": id_empleado})
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)

    def desasignar_empleado(self, connection, id_proyecto, id_empleado):
        cursor = connection.cursor()
        try:
            cursor.execute("""DELETE FROM PROYECTO_EMPLEADO
                WHERE id_proyecto=:p AND id_empleado=:e""",
                {"p": id_proyecto, "e": id_empleado})
            connection.commit()
            return cursor.rowcount > 0
        except Exception:
            connection.rollback()
            raise
        finally:
            self._cerrar(cursor, connection)


class RegistroTiempoRepository(RepositorioBase):
    def crear_tabla(self, connection):
        cursor=connection.cursor()
        try:
            cursor.execute("""CREATE TABLE REGISTROS_TIEMPO(
                id_registro NUMBER PRIMARY KEY, fecha DATE NOT NULL,
                horas_trabajadas NUMBER(5,2) CHECK(horas_trabajadas>0 AND horas_trabajadas<=24),
                descripcion_tarea VARCHAR2(500) NOT NULL,
                empleado_id NUMBER NOT NULL REFERENCES EMPLEADOS(id_empleado),
                proyecto_id NUMBER NOT NULL REFERENCES PROYECTOS(id_proyecto))""")
            connection.commit()
        finally: self._cerrar(cursor, connection)

    def guardar(self, connection, r: RegistroTiempo):
        cursor=connection.cursor()
        try:
            cursor.execute("INSERT INTO REGISTROS_TIEMPO VALUES (:id,:fecha,:horas,:descripcion,:empleado,:proyecto)",
                {"id":r.obtener_id_registro(),"fecha":r.obtener_fecha(),"horas":r.obtener_horas_trabajadas(),
                 "descripcion":r.obtener_descripcion_tarea(),"empleado":r.obtener_empleado_id(),
                 "proyecto":r.obtener_proyecto_id()})
            connection.commit()
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def buscar_por_id(self, connection, id_registro):
        cursor=connection.cursor()
        try:
            cursor.execute("SELECT * FROM REGISTROS_TIEMPO WHERE id_registro=:id", {"id":id_registro})
            r=cursor.fetchone(); return RegistroTiempo(*r) if r else None
        finally: self._cerrar(cursor, connection)

    def listar(self, connection):
        cursor=connection.cursor()
        try:
            cursor.execute("SELECT * FROM REGISTROS_TIEMPO ORDER BY id_registro")
            return [RegistroTiempo(*r) for r in cursor.fetchall()]
        finally: self._cerrar(cursor, connection)

    def actualizar(self, connection, r: RegistroTiempo):
        cursor=connection.cursor()
        try:
            cursor.execute("""UPDATE REGISTROS_TIEMPO SET fecha=:fecha,horas_trabajadas=:horas,
                descripcion_tarea=:descripcion,empleado_id=:empleado,proyecto_id=:proyecto
                WHERE id_registro=:id""",
                {"fecha":r.obtener_fecha(),"horas":r.obtener_horas_trabajadas(),
                 "descripcion":r.obtener_descripcion_tarea(),"empleado":r.obtener_empleado_id(),
                 "proyecto":r.obtener_proyecto_id(),"id":r.obtener_id_registro()})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def eliminar(self, connection, id_registro):
        cursor=connection.cursor()
        try:
            cursor.execute("DELETE FROM REGISTROS_TIEMPO WHERE id_registro=:id", {"id":id_registro})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)


class ReporteRepository(RepositorioBase):
    def crear_tabla(self, connection):
        cursor=connection.cursor()
        try:
            cursor.execute("""CREATE TABLE REPORTES(
                id_reporte NUMBER PRIMARY KEY, tipo VARCHAR2(50) NOT NULL,
                fecha_generacion DATE NOT NULL, contenido CLOB NOT NULL)""")
            connection.commit()
        finally: self._cerrar(cursor, connection)

    def guardar(self, connection, r: Reporte):
        cursor=connection.cursor()
        try:
            cursor.execute("INSERT INTO REPORTES VALUES (:id,:tipo,:fecha,:contenido)",
                {"id":r.obtener_id_reporte(),"tipo":r.obtener_tipo(),
                 "fecha":r.obtener_fecha_generacion(),"contenido":r.obtener_contenido()})
            connection.commit()
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def buscar_por_id(self, connection, id_reporte):
        cursor=connection.cursor()
        try:
            cursor.execute("SELECT id_reporte,tipo,fecha_generacion,DBMS_LOB.SUBSTR(contenido,4000,1) FROM REPORTES WHERE id_reporte=:id",
                           {"id":id_reporte})
            r=cursor.fetchone(); return Reporte(*r) if r else None
        finally: self._cerrar(cursor, connection)

    def listar(self, connection):
        cursor=connection.cursor()
        try:
            cursor.execute("SELECT id_reporte,tipo,fecha_generacion,DBMS_LOB.SUBSTR(contenido,4000,1) FROM REPORTES ORDER BY id_reporte")
            return [Reporte(*r) for r in cursor.fetchall()]
        finally: self._cerrar(cursor, connection)

    def actualizar(self, connection, r: Reporte):
        cursor=connection.cursor()
        try:
            cursor.execute("UPDATE REPORTES SET tipo=:tipo,fecha_generacion=:fecha,contenido=:contenido WHERE id_reporte=:id",
                {"tipo":r.obtener_tipo(),"fecha":r.obtener_fecha_generacion(),
                 "contenido":r.obtener_contenido(),"id":r.obtener_id_reporte()})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)

    def eliminar(self, connection, id_reporte):
        cursor=connection.cursor()
        try:
            cursor.execute("DELETE FROM REPORTES WHERE id_reporte=:id", {"id":id_reporte})
            connection.commit(); return cursor.rowcount > 0
        except Exception: connection.rollback(); raise
        finally: self._cerrar(cursor, connection)


# ============================================================
# SINCRONIZACION DE SEGURIDAD PARA EMPLEADOS
# ============================================================
def sincronizar_columna_contrasena_hash(connection):
    """Amplia CONTRASENA_HASH para admitir hashes Argon2id completos."""
    cursor = connection.cursor()
    try:
        cursor.execute("""SELECT DATA_LENGTH, CHAR_LENGTH
            FROM USER_TAB_COLUMNS
            WHERE TABLE_NAME='EMPLEADOS'
              AND COLUMN_NAME='CONTRASENA_HASH'""")
        fila = cursor.fetchone()
        if fila is None:
            raise RuntimeError("La tabla EMPLEADOS no tiene la columna CONTRASENA_HASH")
        longitud_actual = max(int(fila[0] or 0), int(fila[1] or 0))
        if longitud_actual < 255:
            cursor.execute(
                "ALTER TABLE EMPLEADOS MODIFY CONTRASENA_HASH VARCHAR2(255)"
            )
            connection.commit()
            return True
        return False
    except Exception:
        connection.rollback()
        raise
    finally:
        RepositorioBase._cerrar(cursor, connection)


# ============================================================
# AUTENTICACION CON ARGON2ID
# ============================================================
class ServicioAutenticacion:
    _hasher = PasswordHasher()

    @classmethod
    def generar_hash(cls, contrasena: str) -> str:
        cls._validar_contrasena(contrasena)
        return cls._hasher.hash(contrasena)

    @classmethod
    def verificar_contrasena(cls, hash_guardado: str, contrasena: str) -> bool:
        try:
            return cls._hasher.verify(hash_guardado, contrasena)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    @classmethod
    def necesita_actualizacion(cls, hash_guardado: str) -> bool:
        try:
            return cls._hasher.check_needs_rehash(hash_guardado)
        except (VerificationError, InvalidHashError):
            return False

    @staticmethod
    def _validar_contrasena(contrasena: str):
        if len(contrasena) < 10:
            raise ValueError("La contrasena debe tener al menos 10 caracteres")
        if not any(c.isupper() for c in contrasena):
            raise ValueError("La contrasena debe incluir una mayuscula")
        if not any(c.islower() for c in contrasena):
            raise ValueError("La contrasena debe incluir una minuscula")
        if not any(c.isdigit() for c in contrasena):
            raise ValueError("La contrasena debe incluir un numero")


def autenticar_usuario(nombre_usuario: str, contrasena: str) -> Optional[Empleado]:
    repository = EmpleadoRepository()
    empleado = repository.buscar_por_usuario(
        database.get_connection(), nombre_usuario
    )
    if empleado is None or not empleado.autenticar(contrasena):
        return None
    hash_actual = empleado.obtener_contrasena_hash()
    if ServicioAutenticacion.necesita_actualizacion(hash_actual):
        repository.actualizar_hash_contrasena(
            database.get_connection(),
            empleado.obtener_id_empleado(),
            ServicioAutenticacion.generar_hash(contrasena),
        )
    return empleado


def cambiar_contrasena(empleado: Empleado, contrasena_actual: str,
                        nueva_contrasena: str) -> bool:
    if not empleado.autenticar(contrasena_actual):
        return False
    nuevo_hash = ServicioAutenticacion.generar_hash(nueva_contrasena)
    return EmpleadoRepository().actualizar_hash_contrasena(
        database.get_connection(), empleado.obtener_id_empleado(), nuevo_hash
    )


# ============================================================
# CLIMA DE LOS PROYECTOS
# ============================================================
class ErrorClima(Exception):
    """Error controlado al consultar WeatherAPI."""


class ClimaProyecto:
    def __init__(self, id_proyecto: int, nombre_proyecto: str, ubicacion: str,
                 fecha_actualizacion: str, condicion: str, temperatura_c: Decimal,
                 sensacion_termica_c: Decimal, humedad: int,
                 viento_kph: Decimal, precipitacion_mm: Decimal,
                 indice_uv: Decimal, es_dia: bool):
        self.__id_proyecto = id_proyecto
        self.__nombre_proyecto = nombre_proyecto
        self.__ubicacion = ubicacion
        self.__fecha_actualizacion = fecha_actualizacion
        self.__condicion = condicion
        self.__temperatura_c = Decimal(str(temperatura_c))
        self.__sensacion_termica_c = Decimal(str(sensacion_termica_c))
        self.__humedad = int(humedad)
        self.__viento_kph = Decimal(str(viento_kph))
        self.__precipitacion_mm = Decimal(str(precipitacion_mm))
        self.__indice_uv = Decimal(str(indice_uv))
        self.__es_dia = bool(es_dia)

    def obtener_id_proyecto(self): return self.__id_proyecto
    def obtener_nombre_proyecto(self): return self.__nombre_proyecto
    def obtener_ubicacion(self): return self.__ubicacion
    def obtener_fecha_actualizacion(self): return self.__fecha_actualizacion
    def obtener_condicion(self): return self.__condicion
    def obtener_temperatura_c(self): return self.__temperatura_c
    def obtener_sensacion_termica_c(self): return self.__sensacion_termica_c
    def obtener_humedad(self): return self.__humedad
    def obtener_viento_kph(self): return self.__viento_kph
    def obtener_precipitacion_mm(self): return self.__precipitacion_mm
    def obtener_indice_uv(self): return self.__indice_uv
    def obtener_es_dia(self): return self.__es_dia

    def obtener_resumen(self) -> str:
        momento = "dia" if self.__es_dia else "noche"
        return (
            f"Proyecto: {self.__nombre_proyecto} (ID {self.__id_proyecto})\n"
            f"Ubicacion: {self.__ubicacion}\n"
            f"Condicion: {self.__condicion} ({momento})\n"
            f"Temperatura: {self.__temperatura_c} C\n"
            f"Sensacion termica: {self.__sensacion_termica_c} C\n"
            f"Humedad: {self.__humedad}%\n"
            f"Viento: {self.__viento_kph} km/h\n"
            f"Precipitacion: {self.__precipitacion_mm} mm\n"
            f"Indice UV: {self.__indice_uv}\n"
            f"Actualizado: {self.__fecha_actualizacion}"
        )


class APIClima:
    URL = "https://api.weatherapi.com/v1/current.json"

    def __init__(self, token: str, timeout: int = 10):
        if not token:
            raise ValueError("Falta weatherapi_token en el archivo .env")
        self.__token = token
        self.__timeout = timeout

    def obtener_clima(self, ubicacion: str) -> dict:
        if not ubicacion or not ubicacion.strip():
            raise ValueError("Debe indicar coordenadas o una ciudad para consultar el clima")
        parametros = {
            "key": self.__token,
            "q": ubicacion,
            "lang": "es",
            "aqi": "no",
        }
        try:
            respuesta = requests.get(
                self.URL,
                params=parametros,
                timeout=self.__timeout,
            )
            self.__validar_respuesta(respuesta)
            datos = respuesta.json()
        except requests.Timeout as error:
            raise ErrorClima("WeatherAPI no respondio dentro del tiempo esperado") from error
        except requests.ConnectionError as error:
            raise ErrorClima("No fue posible conectarse con WeatherAPI") from error
        except requests.RequestException as error:
            raise ErrorClima(f"Error de comunicacion con WeatherAPI: {error}") from error
        except ValueError as error:
            raise ErrorClima("WeatherAPI entrego una respuesta JSON no valida") from error

        if "location" not in datos or "current" not in datos:
            raise ErrorClima("La respuesta de WeatherAPI no contiene el clima esperado")
        return datos

    @staticmethod
    def __validar_respuesta(respuesta: Response):
        if respuesta.ok:
            return
        mensaje = f"Error HTTP {respuesta.status_code}"
        try:
            error_api = respuesta.json().get("error", {})
            codigo = error_api.get("code")
            detalle = error_api.get("message")
            if codigo or detalle:
                mensaje = f"WeatherAPI {codigo}: {detalle}"
        except ValueError:
            pass
        raise ErrorClima(mensaje)


class ServicioClimaProyecto:
    """Coordina el repositorio de proyectos y WeatherAPI.

    No guarda el clima en Oracle, porque representa informacion actual y
    cambiante. Obtiene las coordenadas del proyecto y consulta la API.
    """
    def __init__(self, proyecto_repository: ProyectoRepository,
                 api_clima: APIClima):
        self.__proyecto_repository = proyecto_repository
        self.__api_clima = api_clima

    def consultar_por_id(self, id_proyecto: int) -> ClimaProyecto:
        proyecto = self.__proyecto_repository.buscar_por_id(
            connection=database.get_connection(),
            id_proyecto=id_proyecto,
        )
        if proyecto is None:
            raise ValueError(f"No existe un proyecto con ID {id_proyecto}")

        latitud, longitud = proyecto.obtener_coordenadas()
        if latitud is not None and longitud is not None:
            consulta_ubicacion = f"{latitud},{longitud}"
        else:
            consulta_ubicacion = f"{proyecto.obtener_ciudad()}, {proyecto.obtener_pais()}"
        datos = self.__api_clima.obtener_clima(consulta_ubicacion)
        ubicacion_api = datos["location"]
        clima_api = datos["current"]

        nombre_ubicacion = ", ".join(
            valor for valor in (
                ubicacion_api.get("name"),
                ubicacion_api.get("region"),
                ubicacion_api.get("country"),
            ) if valor
        )

        return ClimaProyecto(
            id_proyecto=proyecto.obtener_id_proyecto(),
            nombre_proyecto=proyecto.obtener_nombre(),
            ubicacion=nombre_ubicacion,
            fecha_actualizacion=clima_api.get("last_updated", "Sin informacion"),
            condicion=clima_api.get("condition", {}).get("text", "Sin informacion"),
            temperatura_c=clima_api.get("temp_c", 0),
            sensacion_termica_c=clima_api.get("feelslike_c", 0),
            humedad=clima_api.get("humidity", 0),
            viento_kph=clima_api.get("wind_kph", 0),
            precipitacion_mm=clima_api.get("precip_mm", 0),
            indice_uv=clima_api.get("uv", 0),
            es_dia=clima_api.get("is_day", 0) == 1,
        )

    def consultar_todos(self) -> list[ClimaProyecto]:
        proyectos = self.__proyecto_repository.listar(database.get_connection())
        resultados = []
        for proyecto in proyectos:
            try:
                resultados.append(self.consultar_por_id(proyecto.obtener_id_proyecto()))
            except ErrorClima as error:
                print(f"No se pudo consultar {proyecto.obtener_nombre()}: {error}")
        return resultados


def crear_servicio_clima() -> ServicioClimaProyecto:
    return ServicioClimaProyecto(
        proyecto_repository=ProyectoRepository(),
        api_clima=APIClima(token=os.getenv("weatherapi_token")),
    )


def consultar_clima_proyecto(id_proyecto: int):
    clima = crear_servicio_clima().consultar_por_id(id_proyecto)
    print(clima.obtener_resumen())
    return clima


# ============================================================
# SINCRONIZACION DEL ESQUEMA DE PROYECTOS
# ============================================================
def sincronizar_columnas_proyecto(connection):
    """Agrega solamente las columnas geograficas que falten.

    Es idempotente: puede ejecutarse cada vez que inicia el programa.
    No elimina datos ni vuelve a crear la tabla PROYECTOS.
    """
    cursor = connection.cursor()
    columnas_requeridas = {
        "PAIS": "VARCHAR2(100) DEFAULT 'POR DEFINIR' NOT NULL",
        "CIUDAD": "VARCHAR2(100) DEFAULT 'POR DEFINIR' NOT NULL",
        "DIRECCION": "VARCHAR2(250)",
        "LATITUD": "NUMBER(10,7)",
        "LONGITUD": "NUMBER(10,7)",
        "ZONA_HORARIA": "VARCHAR2(50) DEFAULT 'UTC' NOT NULL",
    }
    try:
        cursor.execute("""SELECT COLUMN_NAME FROM USER_TAB_COLUMNS
                           WHERE TABLE_NAME = 'PROYECTOS'""")
        existentes = {fila[0].upper() for fila in cursor.fetchall()}
        if not existentes:
            raise RuntimeError(
                "La tabla PROYECTOS no existe. Cree primero el esquema de base de datos."
            )
        agregadas = []
        for nombre, definicion in columnas_requeridas.items():
            if nombre not in existentes:
                cursor.execute(f"ALTER TABLE PROYECTOS ADD {nombre} {definicion}")
                agregadas.append(nombre)
        connection.commit()
        return agregadas
    except Exception:
        connection.rollback()
        raise
    finally:
        RepositorioBase._cerrar(cursor, connection)


# ============================================================
# MIGRACION PARA UNA TABLA PROYECTOS YA EXISTENTE
# ============================================================
def migrar_proyectos_a_modelo_geografico(connection):
    """Compatibilidad: sincroniza las columnas geograficas que falten."""
    return sincronizar_columnas_proyecto(connection)


# ============================================================
# CREACION DEL ESQUEMA Y EJEMPLO DE USO
# ============================================================
def crear_esquema_completo():
    """Ejecutar una sola vez sobre un esquema Oracle vacio."""
    EmpleadoRepository().crear_tabla(database.get_connection())
    AdministradorRepository().crear_tabla(database.get_connection())
    GerenteRepository().crear_tabla(database.get_connection())
    DepartamentoRepository().crear_tabla(database.get_connection())
    ProyectoRepository().crear_tabla(database.get_connection())
    RegistroTiempoRepository().crear_tabla(database.get_connection())
    ReporteRepository().crear_tabla(database.get_connection())


# ============================================================
# MENU DE TERMINAL PARA PROYECTOS
# ============================================================
def leer_texto(mensaje: str, obligatorio: bool = True,
               valor_actual: Optional[str] = None) -> str:
    sufijo = f" [{valor_actual}]" if valor_actual is not None else ""
    while True:
        valor = input(f"{mensaje}{sufijo}: ").strip()
        if valor:
            return valor
        if valor_actual is not None:
            return valor_actual
        if not obligatorio:
            return ""
        print("Este dato es obligatorio.")


def leer_entero(mensaje: str) -> int:
    while True:
        try:
            return int(input(f"{mensaje}: ").strip())
        except ValueError:
            print("Ingrese un numero entero valido.")


def leer_decimal(mensaje: str, minimo: Decimal, maximo: Decimal,
                 valor_actual: Optional[Decimal] = None) -> Decimal:
    sufijo = f" [{valor_actual}]" if valor_actual is not None else ""
    while True:
        entrada = input(f"{mensaje}{sufijo}: ").strip().replace(",", ".")
        if not entrada and valor_actual is not None:
            return valor_actual
        try:
            valor = Decimal(entrada)
            if minimo <= valor <= maximo:
                return valor
            print(f"El valor debe estar entre {minimo} y {maximo}.")
        except Exception:
            print("Ingrese un numero decimal valido. Ejemplo: -33.4489")


def leer_decimal_opcional(mensaje: str, minimo: Decimal, maximo: Decimal,
                           valor_actual: Optional[Decimal] = None) -> Optional[Decimal]:
    sufijo = f" [{valor_actual}]" if valor_actual is not None else " [opcional]"
    while True:
        entrada = input(f"{mensaje}{sufijo}: ").strip().replace(",", ".")
        if not entrada:
            return valor_actual
        try:
            valor = Decimal(entrada)
            if minimo <= valor <= maximo:
                return valor
            print(f"El valor debe estar entre {minimo} y {maximo}.")
        except Exception:
            print("Ingrese un decimal valido o presione Enter para omitirlo.")


def leer_coordenadas_opcionales(
        latitud_actual: Optional[Decimal] = None,
        longitud_actual: Optional[Decimal] = None
) -> tuple[Optional[Decimal], Optional[Decimal]]:
    if latitud_actual is None and longitud_actual is None:
        if not confirmar("¿Desea ingresar coordenadas manualmente?"):
            return None, None
    latitud = leer_decimal_opcional(
        "Latitud", Decimal("-90"), Decimal("90"), latitud_actual)
    if latitud is None:
        return None, None
    longitud = leer_decimal_opcional(
        "Longitud", Decimal("-180"), Decimal("180"), longitud_actual)
    if longitud is None:
        print("No se ingreso longitud. Se omitiran ambas coordenadas.")
        return None, None
    return latitud, longitud


def leer_fecha(mensaje: str, valor_actual: Optional[date] = None) -> date:
    sufijo = f" [{valor_actual.isoformat()}]" if valor_actual else ""
    while True:
        entrada = input(f"{mensaje} AAAA-MM-DD{sufijo}: ").strip()
        if not entrada and valor_actual:
            return valor_actual
        try:
            return date.fromisoformat(entrada)
        except ValueError:
            print("Fecha invalida. Use el formato AAAA-MM-DD, por ejemplo 2026-12-10.")


def mostrar_proyecto(proyecto: Proyecto):
    print("\n" + "-" * 70)
    print(f"ID: {proyecto.obtener_id_proyecto()}")
    print(f"Nombre: {proyecto.obtener_nombre()}")
    print(f"Descripcion: {proyecto.obtener_descripcion()}")
    print(f"Fecha de inicio: {proyecto.obtener_fecha_inicio()}")
    print(f"Estado: {proyecto.obtener_estado()}")
    print(f"Ubicacion: {proyecto.obtener_ciudad()}, {proyecto.obtener_pais()}")
    print(f"Direccion: {proyecto.obtener_direccion() or 'Sin direccion'}")
    if proyecto.obtener_latitud() is None:
        print("Coordenadas: no informadas; el clima se consultara por ciudad y pais")
    else:
        print(f"Coordenadas: {proyecto.obtener_latitud()}, {proyecto.obtener_longitud()}")
    print(f"Zona horaria: {proyecto.obtener_zona_horaria()}")


def confirmar(mensaje: str) -> bool:
    while True:
        respuesta = input(f"{mensaje} [S/N]: ").strip().upper()
        if respuesta in {"S", "SI", "SÍ"}:
            return True
        if respuesta in {"N", "NO"}:
            return False
        print("Responda S para si o N para no.")


def seleccionar_estado(estados: list[str],
                       valor_actual: Optional[str] = None) -> str:
    if not estados:
        raise ValueError("Oracle no informa estados permitidos para PROYECTOS")
    while True:
        print("\nEstados permitidos por Oracle:")
        for indice, estado in enumerate(estados, start=1):
            marca = " (actual)" if estado == valor_actual else ""
            print(f"{indice}. {estado}{marca}")
        entrada = input("Seleccione el numero del estado: ").strip()
        if not entrada and valor_actual in estados:
            return valor_actual
        try:
            indice = int(entrada)
            if 1 <= indice <= len(estados):
                return estados[indice - 1]
        except ValueError:
            pass
        print(f"Opcion invalida. Seleccione un numero entre 1 y {len(estados)}.")


def solicitar_datos_proyecto(id_proyecto: int, estados_permitidos: list[str],
                              actual: Optional[Proyecto] = None) -> Proyecto:
    print("\nDeje un campo vacio para conservar el valor actual." if actual else "")
    return Proyecto(
        id_proyecto=id_proyecto,
        nombre=leer_texto("Nombre", valor_actual=actual.obtener_nombre() if actual else None),
        descripcion=leer_texto(
            "Descripcion", obligatorio=False,
            valor_actual=actual.obtener_descripcion() if actual else None),
        fecha_inicio=leer_fecha(
            "Fecha de inicio", actual.obtener_fecha_inicio() if actual else None),
        estado=seleccionar_estado(
            estados_permitidos, actual.obtener_estado() if actual else None),
        pais=leer_texto("Pais", valor_actual=actual.obtener_pais() if actual else None),
        ciudad=leer_texto("Ciudad", valor_actual=actual.obtener_ciudad() if actual else None),
        direccion=leer_texto(
            "Direccion", obligatorio=False,
            valor_actual=actual.obtener_direccion() if actual else None),
        latitud=(coordenadas := leer_coordenadas_opcionales(
            actual.obtener_latitud() if actual else None,
            actual.obtener_longitud() if actual else None))[0],
        longitud=coordenadas[1],
        zona_horaria=leer_texto(
            "Zona horaria, por ejemplo America/Santiago",
            valor_actual=actual.obtener_zona_horaria() if actual else None),
    )


def menu_crear_proyecto(repository: ProyectoRepository):
    print("\n" + "=" * 70)
    print("CREAR NUEVO PROYECTO")
    print("=" * 70)
    print("El sistema solicitara datos generales, ubicacion y coordenadas.")
    print("Puede escribir CANCELAR en el nombre para volver al menu principal.")

    siguiente_id = repository.obtener_siguiente_id(database.get_connection())
    print(f"ID asignado automaticamente: {siguiente_id}")

    nombre = leer_texto("Nombre")
    if nombre.upper() == "CANCELAR":
        print("Creacion cancelada.")
        return

    descripcion = leer_texto("Descripcion", obligatorio=False)
    fecha_inicio = leer_fecha("Fecha de inicio")
    estados_permitidos = repository.obtener_estados_permitidos(
        database.get_connection()
    )
    estado = seleccionar_estado(estados_permitidos)

    print("\n--- Ubicacion internacional del proyecto ---")
    pais = leer_texto("Pais")
    ciudad = leer_texto("Ciudad")
    direccion = leer_texto("Direccion", obligatorio=False)
    print("Las coordenadas son opcionales. Si las omite, el clima se consultara por ciudad y pais.")
    latitud, longitud = leer_coordenadas_opcionales()
    zona_horaria = leer_texto(
        "Zona horaria IANA, por ejemplo America/Santiago"
    )

    proyecto = Proyecto(
        id_proyecto=siguiente_id,
        nombre=nombre,
        descripcion=descripcion,
        fecha_inicio=fecha_inicio,
        estado=estado,
        pais=pais,
        ciudad=ciudad,
        direccion=direccion,
        latitud=latitud,
        longitud=longitud,
        zona_horaria=zona_horaria,
    )

    print("\nRevise los datos antes de guardar:")
    mostrar_proyecto(proyecto)
    if not confirmar("¿Desea guardar este proyecto?"):
        print("Creacion cancelada. No se realizaron cambios en Oracle.")
        return

    repository.guardar(database.get_connection(), proyecto)
    print(f"Proyecto creado correctamente con ID {siguiente_id}.")

    if confirmar("¿Desea asignar empleados al proyecto ahora?"):
        while True:
            id_empleado = leer_entero("ID del empleado")
            try:
                repository.asignar_empleado(
                    database.get_connection(), siguiente_id, id_empleado
                )
                print(f"Empleado {id_empleado} asignado al proyecto.")
            except oracledb.IntegrityError:
                print("No se pudo asignar: el empleado no existe o ya esta asignado.")
            if not confirmar("¿Desea asignar otro empleado?"):
                break

    if confirmar("¿Desea consultar inmediatamente el clima del proyecto?"):
        try:
            clima = crear_servicio_clima().consultar_por_id(siguiente_id)
            print("\n" + clima.obtener_resumen())
        except ErrorClima as error:
            print(f"El proyecto fue creado, pero no se pudo consultar el clima: {error}")

    print("\nFlujo de creacion finalizado. Volviendo al menu principal.")


def menu_listar_proyectos(repository: ProyectoRepository):
    proyectos = repository.listar(database.get_connection())
    if not proyectos:
        print("No existen proyectos registrados.")
        return
    print(f"\nProyectos registrados: {len(proyectos)}")
    for proyecto in proyectos:
        mostrar_proyecto(proyecto)


def menu_modificar_proyecto(repository: ProyectoRepository):
    id_proyecto = leer_entero("ID del proyecto que desea modificar")
    actual = repository.buscar_por_id(database.get_connection(), id_proyecto)
    if actual is None:
        print("No existe un proyecto con ese ID.")
        return
    mostrar_proyecto(actual)
    estados_permitidos = repository.obtener_estados_permitidos(
        database.get_connection()
    )
    modificado = solicitar_datos_proyecto(
        id_proyecto, estados_permitidos, actual
    )
    if repository.actualizar(database.get_connection(), modificado):
        print("Proyecto modificado correctamente.")
    else:
        print("No fue posible modificar el proyecto.")


def menu_eliminar_proyecto(repository: ProyectoRepository):
    id_proyecto = leer_entero("ID del proyecto que desea eliminar")
    actual = repository.buscar_por_id(database.get_connection(), id_proyecto)
    if actual is None:
        print("No existe un proyecto con ese ID.")
        return
    mostrar_proyecto(actual)
    confirmacion = input("Escriba ELIMINAR para confirmar: ").strip()
    if confirmacion != "ELIMINAR":
        print("Eliminacion cancelada.")
        return
    if repository.eliminar(database.get_connection(), id_proyecto):
        print("Proyecto eliminado correctamente.")


def menu_consultar_clima(repository: ProyectoRepository):
    id_proyecto = leer_entero("ID del proyecto")
    proyecto = repository.buscar_por_id(database.get_connection(), id_proyecto)
    if proyecto is None:
        print("No existe un proyecto con ese ID.")
        return
    if (proyecto.obtener_pais().upper() == "POR DEFINIR" or
            proyecto.obtener_ciudad().upper() == "POR DEFINIR"):
        print("El proyecto todavia no tiene una ubicacion geografica valida.")
        return
    clima = crear_servicio_clima().consultar_por_id(id_proyecto)
    print("\n" + clima.obtener_resumen())


def solicitar_contrasena_nueva() -> str:
    while True:
        nueva = getpass("Contrasena nueva: ")
        confirmacion = getpass("Repita la contrasena: ")
        if nueva != confirmacion:
            print("Las contrasenas no coinciden.")
            continue
        try:
            ServicioAutenticacion._validar_contrasena(nueva)
            return nueva
        except ValueError as error:
            print(f"Contrasena invalida: {error}")


def seleccionar_rol(registrador: Optional[Empleado] = None) -> str:
    if registrador and registrador.obtener_rol().upper() == "ADMINISTRADOR":
        roles = ("EMPLEADO", "GERENTE", "ADMINISTRADOR")
    else:
        roles = ("EMPLEADO",)
    while True:
        print("\nRoles disponibles:")
        for indice, rol in enumerate(roles, start=1):
            print(f"{indice}. {rol}")
        entrada = input("Seleccione el numero del rol: ").strip()
        try:
            indice = int(entrada)
            if 1 <= indice <= len(roles):
                return roles[indice - 1]
        except ValueError:
            pass
        print("Opcion invalida.")


def registrar_usuario_terminal(registrador: Optional[Empleado] = None) -> Optional[Empleado]:
    repository = EmpleadoRepository()
    print("\n" + "=" * 70)
    print("REGISTRO DE USUARIO")
    print("=" * 70)
    print("El nombre de usuario debe ser unico.")

    while True:
        nombre_usuario = leer_texto("Nombre de usuario").strip()
        existente = repository.buscar_por_usuario(
            database.get_connection(), nombre_usuario
        )
        if existente is None:
            break
        print("Ese nombre de usuario ya esta registrado.")

    contrasena = solicitar_contrasena_nueva()
    rol = seleccionar_rol(registrador)
    empleado = Empleado(
        id_empleado=repository.obtener_siguiente_id(database.get_connection()),
        nombre=leer_texto("Nombre completo"),
        direccion=leer_texto("Direccion", obligatorio=False),
        telefono=leer_texto("Telefono", obligatorio=False),
        correo_electronico=leer_texto("Correo electronico"),
        fecha_inicio_contrato=leer_fecha("Fecha de inicio del contrato"),
        salario=leer_decimal(
            "Salario", Decimal("0"), Decimal("9999999999.99")
        ),
        nombre_usuario=nombre_usuario,
        contrasena_hash=ServicioAutenticacion.generar_hash(contrasena),
        rol=rol,
    )

    print("\nRevise los datos:")
    print(f"ID: {empleado.obtener_id_empleado()}")
    print(f"Nombre: {empleado.obtener_nombre()}")
    print(f"Usuario: {empleado.obtener_nombre_usuario()}")
    print(f"Correo: {empleado.obtener_correo_electronico()}")
    print(f"Rol: {empleado.obtener_rol()}")
    if not confirmar("¿Desea registrar este usuario?"):
        print("Registro cancelado.")
        return None

    repository.guardar(database.get_connection(), empleado)
    print("Usuario registrado correctamente. La contrasena no se almaceno en texto plano.")
    return empleado


def restablecer_administrador_inicial() -> bool:
    """Restablece desde terminal la cuenta definida en .env o admin por defecto."""
    usuario = os.getenv("default_admin_user", "admin")
    contrasena = os.getenv("default_admin_password", "Admin2026Seguro")
    repository = EmpleadoRepository()
    empleado = repository.buscar_por_usuario(database.get_connection(), usuario)
    if empleado is None:
        crear_usuario_administrador_por_defecto()
        return True

    nuevo_hash = ServicioAutenticacion.generar_hash(contrasena)
    connection = database.get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""UPDATE EMPLEADOS
            SET contrasena_hash=:hash, rol='ADMINISTRADOR'
            WHERE UPPER(nombre_usuario)=UPPER(:usuario)""",
            {"hash": nuevo_hash, "usuario": usuario})
        connection.commit()
        return cursor.rowcount > 0
    except Exception:
        connection.rollback()
        raise
    finally:
        RepositorioBase._cerrar(cursor, connection)


def crear_usuario_administrador_por_defecto() -> Empleado:
    """Crea un administrador inicial solo cuando EMPLEADOS esta vacia."""
    repository = EmpleadoRepository()
    usuario = os.getenv("default_admin_user", "admin")
    contrasena = os.getenv("default_admin_password", "Admin2026Seguro")
    empleado = Empleado(
        id_empleado=repository.obtener_siguiente_id(database.get_connection()),
        nombre="Administrador del sistema",
        direccion="",
        telefono="",
        correo_electronico=os.getenv("default_admin_email", "admin@sistema.local"),
        fecha_inicio_contrato=date.today(),
        salario=Decimal("0"),
        nombre_usuario=usuario,
        contrasena_hash=ServicioAutenticacion.generar_hash(contrasena),
        rol="ADMINISTRADOR",
    )
    repository.guardar(database.get_connection(), empleado)
    return empleado


def existen_usuarios() -> bool:
    cursor = database.get_connection().cursor()
    connection = cursor.connection
    try:
        cursor.execute("SELECT COUNT(*) FROM EMPLEADOS")
        return int(cursor.fetchone()[0]) > 0
    finally:
        RepositorioBase._cerrar(cursor, connection)


def iniciar_sesion_terminal(intentos_maximos: int = 3) -> Optional[Empleado]:
    if not existen_usuarios():
        administrador = crear_usuario_administrador_por_defecto()
        print("No existian usuarios. Se creo el administrador inicial.")
        print(f"Usuario inicial: {administrador.obtener_nombre_usuario()}")
        print("Contrasena inicial: " + os.getenv(
            "default_admin_password", "Admin2026Seguro"
        ))
        print("Cambie estas credenciales en el archivo .env para un entorno real.")

    print("\n" + "=" * 70)
    print("INICIO DE SESION")
    print("=" * 70)
    print("Escriba RECUPERAR como usuario para restablecer la cuenta inicial.")
    for intento in range(1, intentos_maximos + 1):
        usuario = input("Usuario: ").strip()
        if usuario.upper() == "RECUPERAR":
            confirmacion = input(
                "Escriba RESTABLECER para confirmar el reinicio del administrador: "
            ).strip().upper()
            if confirmacion != "RESTABLECER":
                print("Recuperacion cancelada.")
                continue
            if restablecer_administrador_inicial():
                usuario_inicial = os.getenv("default_admin_user", "admin")
                clave_inicial = os.getenv(
                    "default_admin_password", "Admin2026Seguro"
                )
                print("Administrador restablecido correctamente.")
                print(f"Usuario: {usuario_inicial}")
                print(f"Contrasena: {clave_inicial}")
                print("Ahora ingrese con estas credenciales.")
                continue
        contrasena = getpass("Contrasena: ")
        empleado = autenticar_usuario(usuario, contrasena)
        if empleado:
            print(f"Bienvenido, {empleado.obtener_nombre()} ({empleado.obtener_rol()}).")
            return empleado
        restantes = intentos_maximos - intento
        print("Usuario o contrasena incorrectos.")
        if restantes:
            print(f"Intentos restantes: {restantes}")
    print("Se alcanzo el maximo de intentos. Programa finalizado.")
    return None


def ejecutar_menu():
    try:
        agregadas = sincronizar_columnas_proyecto(database.get_connection())
        if agregadas:
            print("Base de datos actualizada. Columnas agregadas: " + ", ".join(agregadas))
        if sincronizar_columna_contrasena_hash(database.get_connection()):
            print("Base de datos actualizada: CONTRASENA_HASH ampliada a VARCHAR2(255).")
    except (RuntimeError, oracledb.Error) as error:
        print(f"Configuracion pendiente: {error}")
        return
    usuario_autenticado = iniciar_sesion_terminal()
    if usuario_autenticado is None:
        return
    if not usuario_autenticado.tiene_permiso("PROYECTOS"):
        print("Su usuario no tiene permiso para administrar proyectos.")
        return
    repository = ProyectoRepository()
    acciones = {
        "1": lambda: menu_crear_proyecto(repository),
        "2": lambda: menu_listar_proyectos(repository),
        "3": lambda: menu_modificar_proyecto(repository),
        "4": lambda: menu_eliminar_proyecto(repository),
        "5": lambda: menu_consultar_clima(repository),
        "6": lambda: registrar_usuario_terminal(usuario_autenticado),
    }
    while True:
        print("\n" + "=" * 70)
        print("SISTEMA DE PROYECTOS INTERNACIONALES")
        print("=" * 70)
        print("1. Crear proyecto")
        print("2. Listar proyectos")
        print("3. Modificar proyecto")
        print("4. Eliminar proyecto")
        print("5. Consultar clima de un proyecto")
        if usuario_autenticado.obtener_rol().upper() == "ADMINISTRADOR":
            print("6. Registrar usuario")
        print("0. Salir")
        opcion = input("Seleccione una opcion: ").strip()
        if opcion == "0":
            print("Programa finalizado.")
            break
        if (opcion == "6" and
                usuario_autenticado.obtener_rol().upper() != "ADMINISTRADOR"):
            print("Solo un ADMINISTRADOR puede registrar nuevos usuarios.")
            continue
        accion = acciones.get(opcion)
        if accion is None:
            print("Opcion invalida.")
            continue
        try:
            accion()
        except ErrorClima as error:
            print(f"No fue posible consultar el clima: {error}")
        except oracledb.IntegrityError as error:
            print(f"La operacion viola una restriccion de la base de datos: {error}")
        except oracledb.Error as error:
            print(f"Error de Oracle: {error}")
        except ValueError as error:
            print(f"Dato invalido: {error}")


# ============================================================
# INTERFAZ GRAFICA FLET
# ============================================================
class AplicacionProyectosFlet:
    def __init__(self, page: ft.Page):
        self.page = page
        self.usuario: Optional[Empleado] = None
        self.proyectos = ProyectoRepository()
        self.empleados = EmpleadoRepository()
        self.proyecto_seleccionado: Optional[Proyecto] = None
        self.contenido = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO)
        self.switcher = ft.AnimatedSwitcher(
            content=self.contenido,
            transition=ft.AnimatedSwitcherTransition.FADE,
            duration=260,
            reverse_duration=180,
            switch_in_curve=ft.AnimationCurve.EASE_OUT_CUBIC,
            switch_out_curve=ft.AnimationCurve.EASE_IN_CUBIC,
            expand=True,
        )
        self.mensaje = ft.Text("")
        self.cargando = False

        self.page.title = "Sistema de proyectos internacionales"
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.theme = ft.Theme(
            color_scheme_seed=ft.Colors.INDIGO,
            surfaces=ft.ThemeSurfaces.TONAL,
        )
        self.page.dark_theme = ft.Theme(
            color_scheme_seed=ft.Colors.INDIGO,
            surfaces=ft.ThemeSurfaces.TONAL,
        )
        self.page.padding = 0
        self.page.window.width = 1200
        self.page.window.height = 780
        self.page.window.min_width = 760
        self.page.window.min_height = 600
        self._preparar_base_de_datos()
        self.mostrar_login()

    def _preparar_base_de_datos(self):
        sincronizar_columnas_proyecto(database.get_connection())
        sincronizar_columna_contrasena_hash(database.get_connection())
        if not existen_usuarios():
            crear_usuario_administrador_por_defecto()

    def limpiar(self):
        self.page.controls.clear()

    def notificar(self, texto: str, error: bool = False):
        self.mensaje.value = texto
        self.mensaje.color = ft.Colors.ERROR if error else ft.Colors.PRIMARY
        icono = ft.Icons.ERROR_OUTLINE if error else ft.Icons.CHECK_CIRCLE_OUTLINE
        color = ft.Colors.ERROR_CONTAINER if error else ft.Colors.SECONDARY_CONTAINER
        self.page.show_dialog(ft.SnackBar(
            content=ft.Row([ft.Icon(icono), ft.Text(texto, expand=True)]),
            bgcolor=color,
            duration=3500,
        ))
        self.page.update()

    def mostrar_loader(self, mensaje: str = "Procesando..."):
        self.cargando = True
        self.page.show_dialog(ft.AlertDialog(
            modal=True,
            icon=ft.ProgressRing(width=34, height=34, stroke_width=3),
            title=ft.Text(mensaje),
            content=ft.Text("Espere un momento. No cierre la aplicación."),
        ))
        self.page.update()

    def ocultar_loader(self):
        if self.cargando:
            self.page.pop_dialog()
            self.cargando = False
            self.page.update()

    def skeleton_proyectos(self, cantidad: int = 5):
        def linea(ancho, alto=12):
            return ft.Container(width=ancho, height=alto,
                bgcolor=ft.Colors.GREY_300, border_radius=alto)
        tarjetas = []
        for _ in range(cantidad):
            tarjetas.append(ft.Container(
                padding=16, border_radius=14,
                bgcolor=ft.Colors.SURFACE_CONTAINER,
                content=ft.Row([
                    ft.Container(width=42, height=42, border_radius=10,
                                 bgcolor=ft.Colors.GREY_300),
                    ft.Column([linea(210, 14), linea(135), linea(175)], expand=True),
                    linea(70, 28),
                ])))
        return ft.Shimmer(
            base_color=ft.Colors.with_opacity(0.35, ft.Colors.GREY_400),
            highlight_color=ft.Colors.SURFACE,
            content=ft.Column(tarjetas),
        )

    def campo(self, etiqueta: str, password: bool = False,
              expand: bool = True) -> ft.TextField:
        return ft.TextField(
            label=etiqueta,
            password=password,
            can_reveal_password=password,
            expand=expand,
        )

    def mostrar_login(self):
        self.l_usuario = self.campo("Usuario")
        self.l_contrasena = self.campo("Contraseña", password=True)
        self.mensaje = ft.Text("")

        tarjeta = ft.Container(
            width=430,
            padding=32,
            border_radius=18,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            shadow=ft.BoxShadow(blur_radius=24, color=ft.Colors.BLACK_12),
            content=ft.Column([
                ft.Icon(ft.Icons.PUBLIC, size=48, color=ft.Colors.PRIMARY),
                ft.Text("Proyectos internacionales", size=28,
                        weight=ft.FontWeight.BOLD),
                ft.Text("Ingrese con su cuenta para administrar proyectos y consultar el clima.",
                        color=ft.Colors.ON_SURFACE_VARIANT),
                self.l_usuario,
                self.l_contrasena,
                self.mensaje,
                ft.Button("Iniciar sesión", icon=ft.Icons.LOGIN,
                          on_click=self.iniciar_sesion, width=366),
                ft.TextButton("Restablecer administrador inicial",
                              on_click=self.restablecer_admin),
            ], spacing=16, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        )
        self.limpiar()
        self.page.add(ft.Container(
            expand=True,
            alignment=ft.Alignment.CENTER,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=tarjeta,
        ))
        self.page.update()

    def iniciar_sesion(self, e):
        try:
            if not self.l_usuario.value or not self.l_contrasena.value:
                self.notificar("Ingrese usuario y contraseña.", True)
                return
            empleado = autenticar_usuario(
                self.l_usuario.value.strip(), self.l_contrasena.value
            )
            if empleado is None:
                self.notificar("Usuario o contraseña incorrectos.", True)
                return
            if not empleado.tiene_permiso("PROYECTOS"):
                self.notificar("La cuenta no tiene permiso para administrar proyectos.", True)
                return
            self.usuario = empleado
            self.mostrar_principal()
        except Exception as error:
            self.notificar(f"No fue posible iniciar sesión: {error}", True)

    def restablecer_admin(self, e):
        try:
            restablecer_administrador_inicial()
            self.notificar(
                "Administrador restablecido. Usuario: admin | Contraseña: Admin2026Seguro"
            )
        except Exception as error:
            self.notificar(f"No fue posible restablecer la cuenta: {error}", True)

    def mostrar_principal(self):
        destinos = [
            ft.NavigationRailDestination(icon=ft.Icons.DASHBOARD, label="Inicio"),
            ft.NavigationRailDestination(icon=ft.Icons.ADD_LOCATION_ALT, label="Crear"),
            ft.NavigationRailDestination(icon=ft.Icons.LIST_ALT, label="Proyectos"),
            ft.NavigationRailDestination(icon=ft.Icons.CLOUD, label="Clima"),
        ]
        if self.usuario.obtener_rol().upper() == "ADMINISTRADOR":
            destinos.append(ft.NavigationRailDestination(
                icon=ft.Icons.PERSON_ADD, label="Usuarios"))

        self.rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=110,
            destinations=destinos,
            on_change=self.cambiar_seccion,
            trailing=ft.IconButton(icon=ft.Icons.LOGOUT,
                                   tooltip="Cerrar sesión",
                                   on_click=lambda e: self.cerrar_sesion()),
        )
        self.mensaje = ft.Text("")
        encabezado = ft.Container(
            padding=ft.Padding.symmetric(horizontal=24, vertical=14),
            bgcolor=ft.Colors.PRIMARY,
            content=ft.Row([
                ft.Icon(ft.Icons.PUBLIC, color=ft.Colors.ON_PRIMARY),
                ft.Text("Gestión de proyectos", color=ft.Colors.ON_PRIMARY,
                        size=20, weight=ft.FontWeight.BOLD),
                ft.Container(expand=True),
                ft.Text(f"{self.usuario.obtener_nombre()} · {self.usuario.obtener_rol()}",
                        color=ft.Colors.ON_PRIMARY),
            ]),
        )
        self.limpiar()
        self.page.add(ft.Column([
            encabezado,
            ft.Row([
                self.rail,
                ft.VerticalDivider(width=1),
                ft.Container(content=self.switcher, expand=True, padding=24),
            ], expand=True),
        ], expand=True, spacing=0))
        self.vista_inicio()

    async def cambiar_seccion(self, e):
        indice = e.control.selected_index
        vistas = [self.vista_inicio, self.vista_crear,
                  self.vista_listar, self.vista_clima]
        if self.usuario.obtener_rol().upper() == "ADMINISTRADOR":
            vistas.append(self.vista_usuarios)
        resultado = vistas[indice]()
        if asyncio.iscoroutine(resultado):
            await resultado

    def definir_contenido(self, controles):
        self.contenido = ft.Column(
            controls=controles,
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=18,
        )
        self.switcher.content = self.contenido
        self.page.update()

    def cerrar_sesion(self):
        self.usuario = None
        self.proyecto_seleccionado = None
        self.mostrar_login()

    def vista_inicio(self):
        try:
            cantidad = len(self.proyectos.listar(database.get_connection()))
        except Exception:
            cantidad = 0
        self.definir_contenido([
            ft.Row([ft.Icon(ft.Icons.DASHBOARD, size=32), ft.Text("Panel principal", size=30, weight=ft.FontWeight.BOLD)]),
            ft.Text("Administre proyectos internacionales y consulte condiciones meteorológicas actuales."),
            ft.ResponsiveRow([
                ft.Container(col={"sm": 12, "md": 4}, padding=20,
                    bgcolor=ft.Colors.PRIMARY_CONTAINER, border_radius=14,
                    content=ft.Column([ft.Icon(ft.Icons.FOLDER, size=36),
                                      ft.Text(str(cantidad), size=30, weight=ft.FontWeight.BOLD),
                                      ft.Text("Proyectos registrados")])) ,
                ft.Container(col={"sm": 12, "md": 4}, padding=20,
                    bgcolor=ft.Colors.SECONDARY_CONTAINER, border_radius=14,
                    content=ft.Column([ft.Icon(ft.Icons.CLOUD, size=36),
                                      ft.Text("WeatherAPI", size=24, weight=ft.FontWeight.BOLD),
                                      ft.Text("Clima actual por ubicación")])) ,
                ft.Container(col={"sm": 12, "md": 4}, padding=20,
                    bgcolor=ft.Colors.TERTIARY_CONTAINER, border_radius=14,
                    content=ft.Column([ft.Icon(ft.Icons.SECURITY, size=36),
                                      ft.Text("Argon2id", size=24, weight=ft.FontWeight.BOLD),
                                      ft.Text("Autenticación segura")])) ,
            ]),
        ])

    def _crear_campos_proyecto(self, proyecto: Optional[Proyecto] = None):
        valor = lambda getter: str(getter()) if proyecto else ""
        self.p_nombre = self.campo("Nombre")
        self.p_descripcion = self.campo("Descripción")
        self.p_fecha = self.campo("Fecha de inicio (AAAA-MM-DD)")
        self.p_pais = self.campo("País")
        self.p_ciudad = self.campo("Ciudad")
        self.p_direccion = self.campo("Dirección")
        self.p_latitud = self.campo("Latitud opcional")
        self.p_longitud = self.campo("Longitud opcional")
        self.p_zona = self.campo("Zona horaria", expand=True)
        try:
            estados = self.proyectos.obtener_estados_permitidos(database.get_connection())
        except Exception:
            estados = list(Proyecto.ESTADOS_VALIDOS)
        self.p_estado = ft.Dropdown(
            label="Estado", options=[ft.DropdownOption(key=x, text=x) for x in estados],
            value=proyecto.obtener_estado() if proyecto else estados[0], expand=True)
        if proyecto:
            self.p_nombre.value = valor(proyecto.obtener_nombre)
            self.p_descripcion.value = valor(proyecto.obtener_descripcion)
            self.p_fecha.value = proyecto.obtener_fecha_inicio().isoformat()
            self.p_pais.value = valor(proyecto.obtener_pais)
            self.p_ciudad.value = valor(proyecto.obtener_ciudad)
            self.p_direccion.value = valor(proyecto.obtener_direccion)
            self.p_latitud.value = "" if proyecto.obtener_latitud() is None else str(proyecto.obtener_latitud())
            self.p_longitud.value = "" if proyecto.obtener_longitud() is None else str(proyecto.obtener_longitud())
            self.p_zona.value = valor(proyecto.obtener_zona_horaria)
        else:
            self.p_zona.value = "America/Santiago"

    def _proyecto_desde_formulario(self, id_proyecto: int) -> Proyecto:
        requeridos = [self.p_nombre, self.p_fecha, self.p_pais,
                      self.p_ciudad, self.p_zona]
        if any(not c.value or not str(c.value).strip() for c in requeridos):
            raise ValueError("Complete nombre, fecha, país, ciudad y zona horaria.")
        latitud = Decimal(self.p_latitud.value.replace(",", ".")) if self.p_latitud.value.strip() else None
        longitud = Decimal(self.p_longitud.value.replace(",", ".")) if self.p_longitud.value.strip() else None
        return Proyecto(
            id_proyecto, self.p_nombre.value.strip(), self.p_descripcion.value.strip(),
            date.fromisoformat(self.p_fecha.value.strip()), self.p_estado.value,
            self.p_pais.value.strip(), self.p_ciudad.value.strip(),
            self.p_direccion.value.strip(), latitud, longitud,
            self.p_zona.value.strip())

    def formulario_proyecto(self, titulo: str, guardar, proyecto=None):
        self._crear_campos_proyecto(proyecto)
        return [
            ft.Row([ft.Icon(ft.Icons.EDIT_NOTE, size=32),
                    ft.Text(titulo, size=30, weight=ft.FontWeight.BOLD)]),
            self.mensaje,
            ft.ResponsiveRow([
                ft.Container(self.p_nombre, col={"sm": 12, "md": 6}),
                ft.Container(self.p_estado, col={"sm": 12, "md": 6}),
                ft.Container(self.p_descripcion, col=12),
                ft.Container(self.p_fecha, col={"sm": 12, "md": 6}),
                ft.Container(self.p_zona, col={"sm": 12, "md": 6}),
                ft.Container(self.p_pais, col={"sm": 12, "md": 6}),
                ft.Container(self.p_ciudad, col={"sm": 12, "md": 6}),
                ft.Container(self.p_direccion, col=12),
                ft.Container(self.p_latitud, col={"sm": 12, "md": 6}),
                ft.Container(self.p_longitud, col={"sm": 12, "md": 6}),
            ]),
            ft.Text("Las coordenadas son opcionales. Sin ellas se consultará el clima por ciudad y país.",
                    color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([ft.Button("Guardar", icon=ft.Icons.SAVE, on_click=guardar),
                    ft.TextButton("Cancelar", on_click=self.abrir_listado)]),
        ]

    def vista_crear(self):
        self.definir_contenido(self.formulario_proyecto(
            "Crear proyecto", self.guardar_nuevo_proyecto))

    async def guardar_nuevo_proyecto(self, e):
        self.mostrar_loader("Guardando proyecto")
        try:
            nuevo_id = self.proyectos.obtener_siguiente_id(database.get_connection())
            proyecto = self._proyecto_desde_formulario(nuevo_id)
            await asyncio.to_thread(
                self.proyectos.guardar, database.get_connection(), proyecto)
            self.ocultar_loader()
            await self.vista_listar()
            self.notificar(f"Proyecto {nuevo_id} creado correctamente.")
        except Exception as error:
            self.ocultar_loader()
            self.notificar(f"No fue posible crear el proyecto: {error}", True)

    async def abrir_listado(self, e=None):
        await self.vista_listar()

    async def vista_listar(self, e=None):
        self.definir_contenido([
            ft.Row([ft.Icon(ft.Icons.FOLDER_COPY, size=32),
                    ft.Text("Proyectos", size=30, weight=ft.FontWeight.BOLD)]),
            self.skeleton_proyectos(),
        ])
        await asyncio.sleep(0.15)
        try:
            proyectos = await asyncio.to_thread(
                self.proyectos.listar, database.get_connection()
            )
            filas = []
            for p in proyectos:
                filas.append(ft.DataRow(cells=[
                    ft.DataCell(ft.Text(str(p.obtener_id_proyecto()))),
                    ft.DataCell(ft.Text(p.obtener_nombre())),
                    ft.DataCell(ft.Text(f"{p.obtener_ciudad()}, {p.obtener_pais()}")),
                    ft.DataCell(ft.Text(p.obtener_estado())),
                    ft.DataCell(ft.Row([
                        ft.IconButton(ft.Icons.EDIT, tooltip="Editar",
                            on_click=lambda e, proyecto=p: self.vista_editar(proyecto)),
                        ft.IconButton(ft.Icons.DELETE, tooltip="Eliminar",
                            on_click=lambda e, proyecto=p: self.confirmar_eliminar(proyecto)),
                        ft.IconButton(ft.Icons.CLOUD, tooltip="Clima",
                            data=p, on_click=self.consultar_clima_desde_boton),
                    ])),
                ]))
            tabla = ft.DataTable(
                columns=[ft.DataColumn(ft.Text("ID")), ft.DataColumn(ft.Text("Nombre")),
                         ft.DataColumn(ft.Text("Ubicación")), ft.DataColumn(ft.Text("Estado")),
                         ft.DataColumn(ft.Text("Acciones"))], rows=filas)
            self.definir_contenido([
                ft.Row([ft.Row([ft.Icon(ft.Icons.FOLDER_COPY, size=32), ft.Text("Proyectos", size=30, weight=ft.FontWeight.BOLD)]),
                        ft.Container(expand=True),
                        ft.Button("Nuevo", icon=ft.Icons.ADD,
                                  on_click=lambda e: self.vista_crear())]),
                self.mensaje,
                ft.Row([tabla], scroll=ft.ScrollMode.AUTO),
            ])
        except Exception as error:
            self.definir_contenido([ft.Text(f"Error al listar proyectos: {error}")])

    def vista_editar(self, proyecto: Proyecto):
        self.proyecto_seleccionado = proyecto
        self.definir_contenido(self.formulario_proyecto(
            f"Modificar proyecto #{proyecto.obtener_id_proyecto()}",
            self.guardar_edicion, proyecto))

    def guardar_edicion(self, e):
        try:
            proyecto = self._proyecto_desde_formulario(
                self.proyecto_seleccionado.obtener_id_proyecto())
            self.proyectos.actualizar(database.get_connection(), proyecto)
            self.vista_listar()
            self.notificar("Proyecto modificado correctamente.")
        except Exception as error:
            self.notificar(f"No fue posible modificar: {error}", True)

    def confirmar_eliminar(self, proyecto: Proyecto):
        def eliminar(e):
            try:
                self.proyectos.eliminar(database.get_connection(), proyecto.obtener_id_proyecto())
                self.page.pop_dialog()
                self.vista_listar()
                self.notificar("Proyecto eliminado correctamente.")
            except Exception as error:
                self.page.pop_dialog()
                self.notificar(f"No fue posible eliminar: {error}", True)
        dialogo = ft.AlertDialog(
            modal=True, icon=ft.Icon(ft.Icons.WARNING_AMBER, color=ft.Colors.ERROR),
            title=ft.Text("Eliminar proyecto"),
            content=ft.Text(f"¿Desea eliminar {proyecto.obtener_nombre()}?"),
            actions=[ft.TextButton("Cancelar", on_click=lambda e: self.page.pop_dialog()),
                     ft.Button("Eliminar", on_click=eliminar)])
        self.page.show_dialog(dialogo)

    async def consultar_clima_desde_boton(self, e):
        await self.consultar_clima(e.control.data)

    def vista_clima(self):
        try:
            proyectos = self.proyectos.listar(database.get_connection())
            self.c_proyecto = ft.Dropdown(
                label="Proyecto", width=500,
                options=[ft.DropdownOption(key=str(p.obtener_id_proyecto()),
                                           text=f"{p.obtener_nombre()} · {p.obtener_ciudad()}, {p.obtener_pais()}")
                         for p in proyectos])
            self.c_resultado = ft.Text("Seleccione un proyecto para consultar su clima.", size=16)
            self.definir_contenido([
                ft.Row([ft.Icon(ft.Icons.CLOUD, size=32), ft.Text("Clima actual", size=30, weight=ft.FontWeight.BOLD)]),
                self.c_proyecto,
                ft.Button("Consultar clima", icon=ft.Icons.CLOUD,
                          on_click=self.consultar_clima_seleccionado),
                ft.Container(content=self.c_resultado, padding=24,
                             bgcolor=ft.Colors.PRIMARY_CONTAINER, border_radius=14),
            ])
        except Exception as error:
            self.definir_contenido([ft.Text(f"Error: {error}")])

    async def consultar_clima_seleccionado(self, e):
        if not self.c_proyecto.value:
            self.c_resultado.value = "Seleccione un proyecto."
            self.page.update()
            return
        proyecto = self.proyectos.buscar_por_id(
            database.get_connection(), int(self.c_proyecto.value))
        await self.consultar_clima(proyecto, self.c_resultado)

    async def consultar_clima(self, proyecto: Proyecto, destino=None):
        self.mostrar_loader("Consultando condiciones meteorológicas")
        try:
            clima = await asyncio.to_thread(
                crear_servicio_clima().consultar_por_id,
                proyecto.obtener_id_proyecto()
            )
            self.ocultar_loader()
            texto = clima.obtener_resumen()
            if destino:
                destino.value = texto
                self.page.update()
            else:
                self.page.show_dialog(ft.AlertDialog(
                    title=ft.Text("Clima actual"), content=ft.Text(texto),
                    actions=[ft.Button("Cerrar", on_click=lambda e: self.page.pop_dialog())]))
        except Exception as error:
            self.ocultar_loader()
            self.notificar(f"No fue posible consultar el clima: {error}", True)

    def vista_usuarios(self):
        self.u_nombre = self.campo("Nombre completo")
        self.u_usuario = self.campo("Nombre de usuario")
        self.u_correo = self.campo("Correo electrónico")
        self.u_direccion = self.campo("Dirección")
        self.u_telefono = self.campo("Teléfono")
        self.u_fecha = self.campo("Fecha de inicio (AAAA-MM-DD)")
        self.u_salario = self.campo("Salario")
        self.u_clave = self.campo("Contraseña", password=True)
        self.u_confirmar = self.campo("Confirmar contraseña", password=True)
        self.u_rol = ft.Dropdown(label="Rol", value="EMPLEADO", expand=True,
            options=[ft.DropdownOption(key=x, text=x)
                     for x in ("EMPLEADO", "GERENTE", "ADMINISTRADOR")])
        self.definir_contenido([
            ft.Row([ft.Icon(ft.Icons.PERSON_ADD, size=32), ft.Text("Registrar usuario", size=30, weight=ft.FontWeight.BOLD)]),
            self.mensaje,
            ft.ResponsiveRow([
                ft.Container(self.u_nombre, col={"sm": 12, "md": 6}),
                ft.Container(self.u_usuario, col={"sm": 12, "md": 6}),
                ft.Container(self.u_correo, col={"sm": 12, "md": 6}),
                ft.Container(self.u_rol, col={"sm": 12, "md": 6}),
                ft.Container(self.u_direccion, col={"sm": 12, "md": 6}),
                ft.Container(self.u_telefono, col={"sm": 12, "md": 6}),
                ft.Container(self.u_fecha, col={"sm": 12, "md": 6}),
                ft.Container(self.u_salario, col={"sm": 12, "md": 6}),
                ft.Container(self.u_clave, col={"sm": 12, "md": 6}),
                ft.Container(self.u_confirmar, col={"sm": 12, "md": 6}),
            ]),
            ft.Button("Registrar usuario", icon=ft.Icons.PERSON_ADD,
                      on_click=self.guardar_usuario),
        ])

    def guardar_usuario(self, e):
        try:
            requeridos = [self.u_nombre, self.u_usuario, self.u_correo,
                          self.u_fecha, self.u_salario, self.u_clave]
            if any(not x.value or not x.value.strip() for x in requeridos):
                raise ValueError("Complete todos los campos obligatorios.")
            if self.u_clave.value != self.u_confirmar.value:
                raise ValueError("Las contraseñas no coinciden.")
            if self.empleados.buscar_por_usuario(database.get_connection(), self.u_usuario.value):
                raise ValueError("El nombre de usuario ya existe.")
            empleado = Empleado(
                self.empleados.obtener_siguiente_id(database.get_connection()),
                self.u_nombre.value.strip(), self.u_direccion.value.strip(),
                self.u_telefono.value.strip(), self.u_correo.value.strip(),
                date.fromisoformat(self.u_fecha.value.strip()),
                Decimal(self.u_salario.value.replace(",", ".")),
                self.u_usuario.value.strip(),
                ServicioAutenticacion.generar_hash(self.u_clave.value),
                self.u_rol.value)
            self.empleados.guardar(database.get_connection(), empleado)
            self.notificar("Usuario registrado correctamente.")
            self.vista_usuarios()
        except Exception as error:
            self.notificar(f"No fue posible registrar el usuario: {error}", True)


def main(page: ft.Page):
    try:
        AplicacionProyectosFlet(page)
    except Exception as error:
        page.add(ft.Text(f"No fue posible iniciar la aplicación: {error}", color=ft.Colors.ERROR))


if __name__ == "__main__":
    ft.run(main)
